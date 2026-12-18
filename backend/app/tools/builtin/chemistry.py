"""Chemistry tools for labs, formulators and chemical manufacturers.

Deterministic Python except ``compound_lookup``, which reads PubChem's public REST API.

| tool                     | technique                                                           |
|--------------------------|---------------------------------------------------------------------|
| molecular_calculator     | formula parser (groups, hydrates), IUPAC atomic weights, mass %,     |
|                          | monoisotopic mass, unsaturation; empirical / molecular formula       |
| reaction_stoichiometry   | exact balancing (rational null space), limiting reagent, yields,    |
|                          | atom economy, E-factor, raw-material cost per kg of product          |
| solution_prep            | molarity, C1V1 dilution, serial dilutions, Henderson-Hasselbalch     |
|                          | buffer recipes with temperature-corrected pKa and buffer capacity    |
| shelf_life_predictor     | zero / first-order degradation fits, Arrhenius extrapolation with a  |
|                          | confidence bound, Q10, ICH climatic-zone shelf lives                 |
| green_chemistry_scorecard| PMI, E-factor, solvent intensity, CHEM21-style solvent classes,      |
|                          | substitutions, waste cost                                            |
| chemical_storage_planner | hazard classes → storage groups, incompatible pairs per location     |
| compound_lookup          | PubChem properties, Lipinski / Veber screens                         |
"""

from __future__ import annotations

import asyncio
import math
import re
from collections import defaultdict
from fractions import Fraction
from typing import Any, Literal
from urllib.parse import quote

from pydantic import Field, field_validator, model_validator

from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput
from app.tools.builtin.research import fetch_json

R_GAS = 8.314462618  # J/(mol K)


def _r(x: float, n: int = 2) -> float:
    return round(x, n)


# ====================================================================== formula parsing
# IUPAC standard (abridged / conventional) atomic weights; mass number of the longest-lived
# isotope for elements without a standard weight.
ATOMIC_WEIGHTS: dict[str, float] = {
    "H": 1.008, "He": 4.0026, "Li": 6.94, "Be": 9.0122, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "Ne": 20.180, "Na": 22.990, "Mg": 24.305,
    "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45, "Ar": 39.948,
    "K": 39.098, "Ca": 40.078, "Sc": 44.956, "Ti": 47.867, "V": 50.942, "Cr": 51.996,
    "Mn": 54.938, "Fe": 55.845, "Co": 58.933, "Ni": 58.693, "Cu": 63.546, "Zn": 65.38,
    "Ga": 69.723, "Ge": 72.630, "As": 74.922, "Se": 78.971, "Br": 79.904, "Kr": 83.798,
    "Rb": 85.468, "Sr": 87.62, "Y": 88.906, "Zr": 91.224, "Nb": 92.906, "Mo": 95.95,
    "Tc": 98.0, "Ru": 101.07, "Rh": 102.91, "Pd": 106.42, "Ag": 107.87, "Cd": 112.41,
    "In": 114.82, "Sn": 118.71, "Sb": 121.76, "Te": 127.60, "I": 126.90, "Xe": 131.29,
    "Cs": 132.91, "Ba": 137.33, "La": 138.91, "Ce": 140.12, "Pr": 140.91, "Nd": 144.24,
    "Pm": 145.0, "Sm": 150.36, "Eu": 151.96, "Gd": 157.25, "Tb": 158.93, "Dy": 162.50,
    "Ho": 164.93, "Er": 167.26, "Tm": 168.93, "Yb": 173.05, "Lu": 174.97, "Hf": 178.49,
    "Ta": 180.95, "W": 183.84, "Re": 186.21, "Os": 190.23, "Ir": 192.22, "Pt": 195.08,
    "Au": 196.97, "Hg": 200.59, "Tl": 204.38, "Pb": 207.2, "Bi": 208.98, "Po": 209.0,
    "At": 210.0, "Rn": 222.0, "Fr": 223.0, "Ra": 226.0, "Ac": 227.0, "Th": 232.04,
    "Pa": 231.04, "U": 238.03,
}
MONOISOTOPIC: dict[str, float] = {
    "H": 1.0078250, "B": 11.0093054, "C": 12.0, "N": 14.0030740, "O": 15.9949146,
    "F": 18.9984032, "Na": 22.9897693, "Si": 27.9769265, "P": 30.9737620,
    "S": 31.9720707, "Cl": 34.9688527, "K": 38.9637064, "Se": 79.9165218,
    "Br": 78.9183376, "I": 126.9044727,
}
_TOKEN = re.compile(r"([A-Z][a-z]?)|(\d+(?:\.\d+)?)|([(\[{])|([)\]}])")
_CHARGE = re.compile(r"(\^?\d*[+-])$")
_STATE = re.compile(r"\((?:aq|s|l|g)\)$")


def parse_formula(formula: str) -> dict[str, float]:
    """'CuSO4·5H2O' -> {'Cu': 1, 'S': 1, 'O': 9, 'H': 10}. Raises ToolError when invalid."""
    text = _STATE.sub("", formula.strip().replace(" ", ""))
    text = _CHARGE.sub("", text)
    if not text:
        raise ToolError(f"Empty formula '{formula}'.", code="invalid_arguments")
    total: dict[str, float] = defaultdict(float)
    for part in re.split(r"[·•.*]", text):
        if not part:
            raise ToolError(f"Formula '{formula}' has an empty hydrate part.",
                            code="invalid_arguments")
        m = re.match(r"^(\d+(?:\.\d+)?)", part)
        mult = 1.0
        if m and not part[len(m.group(1)):][:1].islower():
            mult = float(m.group(1))
            part = part[len(m.group(1)):]
        for el, n in _parse_group(part, formula).items():
            total[el] += n * mult
    return dict(total)


def _parse_group(text: str, original: str) -> dict[str, float]:
    pos = 0
    stack: list[dict[str, float]] = [defaultdict(float)]
    last: dict[str, float] | str | None = None
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise ToolError(f"Cannot read '{text[pos:]}' in formula '{original}'.",
                            code="invalid_arguments")
        el, num, op, cl = m.groups()
        pos = m.end()
        if el:
            if el not in ATOMIC_WEIGHTS:
                raise ToolError(f"Unknown element '{el}' in '{original}'.",
                                code="invalid_arguments")
            stack[-1][el] += 1
            last = el
        elif num:
            n = float(num)
            if last is None:
                raise ToolError(f"Misplaced number in '{original}'.", code="invalid_arguments")
            if isinstance(last, str):
                stack[-1][last] += n - 1
            else:
                for k, v in last.items():
                    stack[-1][k] += v * (n - 1)
            last = None
        elif op:
            stack.append(defaultdict(float))
            last = None
        elif cl:
            if len(stack) == 1:
                raise ToolError(f"Unbalanced brackets in '{original}'.",
                                code="invalid_arguments")
            grp = stack.pop()
            for k, v in grp.items():
                stack[-1][k] += v
            last = dict(grp)
    if len(stack) != 1:
        raise ToolError(f"Unbalanced brackets in '{original}'.", code="invalid_arguments")
    if not stack[0]:
        raise ToolError(f"No elements in '{original}'.", code="invalid_arguments")
    return dict(stack[0])


def molar_mass(counts: dict[str, float]) -> float:
    return sum(ATOMIC_WEIGHTS[e] * n for e, n in counts.items())


def hill(counts: dict[str, float]) -> str:
    def part(e: str) -> str:
        n = counts[e]
        return e + ("" if n == 1 else f"{n:g}")

    keys = sorted(counts)
    if "C" in counts:
        order = ["C"] + (["H"] if "H" in counts else []) + [k for k in keys
                                                          if k not in ("C", "H")]
    else:
        order = keys
    return "".join(part(e) for e in order)


# ================================================================ molecular calculator
class MolecularInput(ToolInput):
    mode: Literal["formula", "composition"] = Field(
        description="'formula': molar mass and composition of formulas; 'composition': "
                    "empirical (and molecular) formula from mass percentages.")
    formulas: list[str] = Field(default_factory=list, max_length=20,
                                description="formula mode: e.g. ['C6H12O6', 'Ca(OH)2', "
                                            "'CuSO4·5H2O'].")
    mass_g: float | None = Field(default=None, gt=0, le=1e9, description="formula mode: "
                                 "a mass to convert to moles, optional.")
    moles: float | None = Field(default=None, gt=0, le=1e9, description="formula mode: "
                                "moles to convert to grams, optional.")
    composition_pct: dict[str, float] | None = Field(
        default=None, description="composition mode: element -> mass %, e.g. "
                                  "{'C': 40.0, 'H': 6.7, 'O': 53.3}.")
    molar_mass_hint: float | None = Field(default=None, gt=0, le=1e6,
                                          description="composition mode: measured molar "
                                                      "mass (g/mol) to get the molecular "
                                                      "formula, optional.")

    @field_validator("formulas")
    @classmethod
    def _f(cls, v: list[str]) -> list[str]:
        if any(not s.strip() or len(s) > 120 for s in v):
            raise ValueError("each formula must be 1-120 characters")
        return [s.strip() for s in v]

    @model_validator(mode="after")
    def _mode(self) -> MolecularInput:
        if self.mode == "formula" and not self.formulas:
            raise ValueError("formula mode needs formulas")
        if self.mode == "composition":
            if not self.composition_pct or len(self.composition_pct) < 1:
                raise ValueError("composition mode needs composition_pct")
            for el, v in self.composition_pct.items():
                if el not in ATOMIC_WEIGHTS:
                    raise ValueError(f"unknown element '{el}'")
                if not 0 < v <= 100:
                    raise ValueError("percentages must be in (0, 100]")
        return self


class ElementShare(ToolOutput):
    element: str
    atoms: float
    mass_pct: float


class FormulaResult(ToolOutput):
    input: str
    hill_formula: str
    molar_mass: float
    monoisotopic_mass: float | None
    composition: list[ElementShare]
    degree_of_unsaturation: float | None
    moles_from_mass: float | None
    grams_from_moles: float | None


class MolecularOutput(ToolOutput):
    results: list[FormulaResult]
    empirical_formula: str | None
    empirical_mass: float | None
    molecular_formula: str | None
    insights: list[str]


def _formula_result(f: str, a: MolecularInput) -> FormulaResult:
    c = parse_formula(f)
    mm = molar_mass(c)
    mono = (sum(MONOISOTOPIC[e] * n for e, n in c.items())
            if all(e in MONOISOTOPIC for e in c) else None)
    comp = [ElementShare(element=e, atoms=_r(n, 3),
                         mass_pct=_r(ATOMIC_WEIGHTS[e] * n / mm * 100, 3))
            for e, n in sorted(c.items(), key=lambda kv: -ATOMIC_WEIGHTS[kv[0]] * kv[1])]
    dbe = None
    if "C" in c and set(c) <= {"C", "H", "N", "O", "S", "F", "Cl", "Br", "I", "P", "Si"}:
        x = sum(c.get(h, 0) for h in ("F", "Cl", "Br", "I"))
        tetra = c["C"] + c.get("Si", 0)
        tri = c.get("N", 0) + c.get("P", 0)
        dbe = (2 * tetra + 2 + tri - c.get("H", 0) - x) / 2
    return FormulaResult(input=f, hill_formula=hill(c), molar_mass=_r(mm, 4),
                         monoisotopic_mass=_r(mono, 5) if mono is not None else None,
                         composition=comp,
                         degree_of_unsaturation=_r(dbe, 1) if dbe is not None else None,
                         moles_from_mass=_r(a.mass_g / mm, 6) if a.mass_g else None,
                         grams_from_moles=_r(a.moles * mm, 6) if a.moles else None)


def _empirical(pct: dict[str, float]) -> dict[str, int]:
    mol = {e: v / ATOMIC_WEIGHTS[e] for e, v in pct.items()}
    low = min(mol.values())
    ratio = {e: v / low for e, v in mol.items()}
    for mult in range(1, 13):
        scaled = {e: r * mult for e, r in ratio.items()}
        if all(abs(v - round(v)) <= 0.1 * max(1.0, mult / 3) for v in scaled.values()):
            return {e: max(1, round(v)) for e, v in scaled.items()}
    return {e: max(1, round(r)) for e, r in ratio.items()}


def molecular_calc(a: MolecularInput) -> MolecularOutput:
    if a.mode == "formula":
        res = [_formula_result(f, a) for f in a.formulas]
        notes = [f"{r.hill_formula}: {r.molar_mass:g} g/mol." for r in res[:5]]
        for r in res:
            if r.degree_of_unsaturation is not None and (
                    r.degree_of_unsaturation < 0 or r.degree_of_unsaturation % 1):
                notes.append(f"{r.input}: unsaturation {r.degree_of_unsaturation:g} is not a "
                             "whole non-negative number: an ion, radical or a typo?")
        return MolecularOutput(results=res, empirical_formula=None, empirical_mass=None,
                               molecular_formula=None, insights=notes)
    pct = a.composition_pct or {}
    total = sum(pct.values())
    ins: list[str] = []
    if abs(total - 100) > 2:
        if total < 100 and "O" not in pct:
            pct = {**pct, "O": 100 - total}
            ins.append(f"Percentages sum to {total:g}%; the remaining {100 - total:g}% is "
                       "assumed to be oxygen.")
        else:
            ins.append(f"Percentages sum to {total:g}%, not 100: check the analysis.")
    emp = _empirical(pct)
    emp_f = {e: float(n) for e, n in emp.items()}
    em = molar_mass(emp_f)
    mol_f = None
    if a.molar_mass_hint:
        n = max(1, round(a.molar_mass_hint / em))
        mol_f = hill({e: v * n for e, v in emp_f.items()})
        dev = abs(n * em - a.molar_mass_hint) / a.molar_mass_hint * 100
        ins.append(f"Molar mass {a.molar_mass_hint:g} / empirical {em:.2f} = {n}: molecular "
                   f"formula {mol_f}" + (f" (off by {dev:.1f}%)" if dev > 2 else "") + ".")
    ins.insert(0, f"Empirical formula {hill(emp_f)} ({em:.2f} g/mol).")
    return MolecularOutput(results=[], empirical_formula=hill(emp_f), empirical_mass=_r(em, 3),
                           molecular_formula=mol_f, insights=ins)


class MolecularCalculatorTool(Tool[MolecularInput, MolecularOutput]):
    name = "molecular_calculator"
    description = ("Chemistry formula calculator: molar mass with IUPAC atomic weights, "
                   "elemental mass %, monoisotopic mass, degree of unsaturation and "
                   "gram <-> mole conversion for formulas with groups and hydrates "
                   "(e.g. Ca(OH)2, CuSO4·5H2O); or the empirical and molecular formula from "
                   "an elemental analysis.")
    input_model = MolecularInput
    output_model = MolecularOutput
    category = "chemistry"

    async def run(self, args: MolecularInput, ctx: ToolContext) -> MolecularOutput:
        return molecular_calc(args)


# ============================================================== reaction stoichiometry
def _parse_equation(eq: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """Both sides as (coefficient as written, default 1; formula)."""
    parts = re.split(r"\s*(?:<=>|<->|->|=>|→|⟶|=)\s*", eq.strip())
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ToolError("Write the reaction as 'A + B -> C + D'.", code="invalid_arguments")

    def side(s: str) -> list[tuple[int, str]]:
        out = []
        for sp in re.split(r"\s+\+\s+|\s*\+\s*(?=[A-Z(\[\d])", s):
            sp = sp.strip()
            m = re.match(r"^(\d+)\s*(?=[A-Z(\[])", sp)
            coef = int(m.group(1)) if m else 1
            sp = sp[m.end():] if m else sp
            if not sp or coef < 1:
                raise ToolError("Empty species in the equation.", code="invalid_arguments")
            out.append((coef, sp))
        return out

    return side(parts[0]), side(parts[1])


def _split_equation(eq: str) -> tuple[list[str], list[str]]:
    r, p = _parse_equation(eq)
    return [s for _, s in r], [s for _, s in p]


def is_balanced(reactants: list[tuple[int, str]], products: list[tuple[int, str]]) -> bool:
    total: dict[str, float] = defaultdict(float)
    for sign, side in ((1, reactants), (-1, products)):
        for c, sp in side:
            for el, n in parse_formula(sp).items():
                total[el] += sign * c * n
    return all(abs(v) < 1e-9 for v in total.values())


def balance(reactants: list[str], products: list[str]) -> list[int]:
    species = reactants + products
    comps = [parse_formula(s) for s in species]
    elements = sorted({e for c in comps for e in c})
    m = [[Fraction(c.get(e, 0)).limit_denominator(1000) * (1 if j < len(reactants) else -1)
          for j, c in enumerate(comps)] for e in elements]
    rows, cols = len(m), len(species)
    piv_cols: list[int] = []
    r = 0
    for col in range(cols):
        pivot = next((i for i in range(r, rows) if m[i][col] != 0), None)
        if pivot is None:
            continue
        m[r], m[pivot] = m[pivot], m[r]
        pv = m[r][col]
        m[r] = [x / pv for x in m[r]]
        for i in range(rows):
            if i != r and m[i][col] != 0:
                f = m[i][col]
                m[i] = [a - f * b for a, b in zip(m[i], m[r], strict=True)]
        piv_cols.append(col)
        r += 1
        if r == rows:
            break
    free = [c for c in range(cols) if c not in piv_cols]
    if len(free) != 1:
        raise ToolError("This equation balances in more than one way: write the "
                        "coefficients you mean (e.g. '2 A + B -> 2 C'), or split it into "
                        "separate reactions." if free else
                        "This equation cannot be balanced: an element appears on one side "
                        "only.", code="cannot_balance")
    fc = free[0]
    sol = [Fraction(0)] * cols
    sol[fc] = Fraction(1)
    for i, pc in enumerate(piv_cols):
        sol[pc] = -m[i][fc]
    if all(x <= 0 for x in sol):
        sol = [-x for x in sol]
    if any(x <= 0 for x in sol):
        raise ToolError("No positive balance exists: is a species on the wrong side?",
                        code="cannot_balance")
    lcm = 1
    for x in sol:
        lcm = lcm * x.denominator // math.gcd(lcm, x.denominator)
    ints = [int(x * lcm) for x in sol]
    g = 0
    for n in ints:
        g = math.gcd(g, n)
    return [n // g for n in ints]


class StoichInput(ToolInput):
    equation: str = Field(min_length=3, max_length=300,
                          description="Reaction, balanced or not, e.g. 'C3H8 + O2 -> CO2 + "
                                      "H2O' or 'Fe2O3 + CO = Fe + CO2'.")
    reactant_masses_g: dict[str, float] = Field(default_factory=dict,
                                                description="Grams of each reactant "
                                                            "charged, keyed by formula as "
                                                            "written, optional.")
    desired_product: str | None = Field(default=None, max_length=120,
                                        description="Product you are making; defaults to "
                                                    "the first product.")
    actual_yield_g: float | None = Field(default=None, gt=0, le=1e12,
                                         description="Grams of desired product actually "
                                                     "isolated, optional.")
    price_per_kg: dict[str, float] = Field(default_factory=dict,
                                           description="Price per kg of reactants, keyed by "
                                                       "formula, optional.")

    @model_validator(mode="after")
    def _vals(self) -> StoichInput:
        if any(v <= 0 for v in self.reactant_masses_g.values()):
            raise ValueError("reactant masses must be positive")
        if any(v < 0 for v in self.price_per_kg.values()):
            raise ValueError("prices must not be negative")
        return self


class SpeciesLine(ToolOutput):
    formula: str
    role: Literal["reactant", "product"]
    coefficient: int
    molar_mass: float
    charged_g: float | None
    moles: float | None
    used_g: float | None
    left_over_g: float | None
    theoretical_g: float | None


class StoichOutput(ToolOutput):
    balanced_equation: str
    species: list[SpeciesLine]
    limiting_reagent: str | None
    desired_product: str
    theoretical_yield_g: float | None
    percent_yield: float | None
    atom_economy_pct: float
    e_factor: float | None
    raw_material_cost_per_kg_product: float | None
    insights: list[str]


def stoichiometry(a: StoichInput) -> StoichOutput:
    written_r, written_p = _parse_equation(a.equation)
    reactants, products = [s for _, s in written_r], [s for _, s in written_p]
    if len(set(reactants + products)) != len(reactants + products):
        raise ToolError("A species appears twice.", code="invalid_arguments")
    if is_balanced(written_r, written_p):
        # Keep the user's coefficients (reduced): some reactions balance in more than one way.
        written = [c for c, _ in written_r + written_p]
        g = 0
        for c in written:
            g = math.gcd(g, c)
        coefs = [c // g for c in written]
    else:
        coefs = balance(reactants, products)
    species = reactants + products
    mms = {s: molar_mass(parse_formula(s)) for s in species}
    coef = dict(zip(species, coefs, strict=True))
    unknown = [k for k in list(a.reactant_masses_g) + list(a.price_per_kg)
               if k not in reactants]
    if unknown:
        raise ToolError(f"'{unknown[0]}' is not a reactant in the equation (use the formula "
                        "exactly as written).", code="invalid_arguments")
    desired = a.desired_product or products[0]
    if desired not in products:
        raise ToolError(f"'{desired}' is not a product in the equation.",
                        code="invalid_arguments")
    extent = None
    limiting = None
    if a.reactant_masses_g:
        ext = {s: a.reactant_masses_g[s] / mms[s] / coef[s] for s in a.reactant_masses_g}
        limiting = min(ext, key=lambda s: ext[s])
        extent = ext[limiting]
    lines: list[SpeciesLine] = []
    for s in species:
        is_r = s in reactants
        charged = a.reactant_masses_g.get(s) if is_r else None
        used = coef[s] * extent * mms[s] if extent is not None and is_r else None
        theo = coef[s] * extent * mms[s] if extent is not None and not is_r else None
        lines.append(SpeciesLine(
            formula=s, role="reactant" if is_r else "product", coefficient=coef[s],
            molar_mass=_r(mms[s], 3), charged_g=charged,
            moles=_r(charged / mms[s], 6) if charged else None,
            used_g=_r(used, 4) if used is not None and charged is not None else None,
            left_over_g=_r(charged - used, 4) if used is not None and charged is not None
            else None,
            theoretical_g=_r(theo, 4) if theo is not None else None))
    ae = coef[desired] * mms[desired] / sum(coef[s] * mms[s] for s in reactants) * 100
    theo_y = coef[desired] * extent * mms[desired] if extent is not None else None
    pyield = a.actual_yield_g / theo_y * 100 if theo_y and a.actual_yield_g else None
    ef = None
    if a.actual_yield_g and a.reactant_masses_g:
        ef = (sum(a.reactant_masses_g.values()) - a.actual_yield_g) / a.actual_yield_g
    cost = None
    out_g = a.actual_yield_g or theo_y
    if a.price_per_kg and a.reactant_masses_g and out_g:
        cost = sum(a.reactant_masses_g.get(s, 0) / 1000 * p
                   for s, p in a.price_per_kg.items()) / (out_g / 1000)
    lhs = " + ".join(f"{coef[s] if coef[s] > 1 else ''}{s}" for s in reactants)
    rhs = " + ".join(f"{coef[s] if coef[s] > 1 else ''}{s}" for s in products)
    ins = [f"Balanced: {lhs} -> {rhs}."]
    if limiting and theo_y is not None:
        ins.append(f"{limiting} is limiting; theoretical yield of {desired} is "
                   f"{theo_y:,.3g} g.")
        excess = [ln for ln in lines if ln.left_over_g and ln.left_over_g > 1e-9]
        for ln in excess:
            ins.append(f"{ln.formula}: {ln.left_over_g:,.3g} g left over "
                       f"({(ln.left_over_g or 0) / (ln.charged_g or 1) * 100:.0f}% excess).")
        if len(a.reactant_masses_g) < len(reactants):
            ins.append("Not every reactant has a mass; the limiting reagent is chosen among "
                       "those given (others assumed in excess, e.g. air or water).")
    if pyield is not None:
        ins.append(f"Percent yield {pyield:.1f}%" + (
            ": above 100% usually means wet or impure product." if pyield > 100 else "."))
    ins.append(f"Atom economy {ae:.1f}%" + (
        ": most reactant mass ends up as by-products; look for a more atom-efficient "
        "route." if ae < 50 else "."))
    if ef is not None:
        ins.append(f"E-factor {ef:.2f} kg waste per kg product (reactants only; add "
                   "solvents in green_chemistry_scorecard for the full picture).")
    if cost is not None:
        ins.append(f"Raw-material cost about {cost:,.2f} per kg of {desired}.")
    return StoichOutput(balanced_equation=f"{lhs} -> {rhs}", species=lines,
                        limiting_reagent=limiting, desired_product=desired,
                        theoretical_yield_g=_r(theo_y, 4) if theo_y is not None else None,
                        percent_yield=_r(pyield, 2) if pyield is not None else None,
                        atom_economy_pct=_r(ae, 2), e_factor=_r(ef, 3) if ef is not None
                        else None,
                        raw_material_cost_per_kg_product=_r(cost, 2) if cost is not None
                        else None, insights=ins)


class ReactionStoichiometryTool(Tool[StoichInput, StoichOutput]):
    name = "reaction_stoichiometry"
    description = ("Balance a chemical equation exactly, then from charged masses find the "
                   "limiting reagent, excess left over, theoretical and percent yield, atom "
                   "economy, E-factor and raw-material cost per kg of product.")
    input_model = StoichInput
    output_model = StoichOutput
    category = "chemistry"

    async def run(self, args: StoichInput, ctx: ToolContext) -> StoichOutput:
        return stoichiometry(args)


# ======================================================================= solution prep
# pKa at 25 C, dpKa/dT per C, acid form (name, g/mol), base form (name, g/mol).
BUFFERS: dict[str, tuple[float, float, str, float, str, float]] = {
    "acetate": (4.76, 0.0002, "acetic acid", 60.05, "sodium acetate (anhydrous)", 82.03),
    "mes": (6.15, -0.011, "MES free acid", 195.24, "MES sodium salt", 217.22),
    "phosphate": (7.20, -0.0028, "NaH2PO4 (anhydrous)", 119.98, "Na2HPO4 (anhydrous)",
                  141.96),
    "hepes": (7.48, -0.014, "HEPES free acid", 238.30, "HEPES sodium salt", 260.29),
    "tris": (8.07, -0.028, "Tris-HCl", 157.60, "Tris base", 121.14),
    "carbonate": (10.33, -0.009, "NaHCO3", 84.01, "Na2CO3 (anhydrous)", 105.99),
}
_CONC = {"M": 1.0, "mM": 1e-3, "uM": 1e-6}


class SolutionInput(ToolInput):
    mode: Literal["molarity", "dilution", "serial", "buffer"] = Field(
        description="'molarity': mass to weigh for a solution; 'dilution': C1V1 = C2V2; "
                    "'serial': a serial dilution series; 'buffer': a buffer recipe.")
    target_concentration: float | None = Field(default=None, gt=0, le=1e6,
                                               description="molarity/dilution: target "
                                                           "concentration in `unit`.")
    unit: Literal["M", "mM", "uM", "mg/mL", "%w/v"] = Field(
        default="M", description="Concentration unit for molarity and dilution modes.")
    volume_ml: float | None = Field(default=None, gt=0, le=1e7,
                                    description="Final volume, mL (per tube in serial "
                                                "mode).")
    formula: str | None = Field(default=None, max_length=120,
                                description="molarity: solute formula, to get its molar "
                                            "mass.")
    molar_mass: float | None = Field(default=None, gt=0, le=1e7,
                                     description="molarity: molar mass g/mol (instead of a "
                                                 "formula, e.g. for proteins).")
    purity_pct: float = Field(default=100, gt=0, le=100, description="molarity: reagent "
                              "purity or assay, %.")
    stock_concentration: float | None = Field(default=None, gt=0, le=1e6,
                                              description="dilution/serial: stock "
                                                          "concentration, same unit.")
    dilution_factor: float | None = Field(default=None, gt=1, le=1000,
                                          description="serial: fold dilution per step, "
                                                      "e.g. 10 or 2.")
    steps: int | None = Field(default=None, ge=1, le=24, description="serial: number of "
                              "dilution tubes.")
    buffer: Literal["acetate", "mes", "phosphate", "hepes", "tris", "carbonate"] | None = \
        Field(default=None, description="buffer: buffer system.")
    ph: float | None = Field(default=None, gt=0, lt=14, description="buffer: target pH.")
    buffer_molarity: float | None = Field(default=None, gt=0, le=5, description="buffer: "
                                          "total buffer concentration, mol/L.")
    temperature_c: float = Field(default=25, ge=0, le=95, description="buffer: temperature "
                                 "at which the pH should be right.")

    @model_validator(mode="after")
    def _need(self) -> SolutionInput:
        need = {"molarity": ["target_concentration", "volume_ml"],
                "dilution": ["stock_concentration", "target_concentration", "volume_ml"],
                "serial": ["stock_concentration", "dilution_factor", "steps", "volume_ml"],
                "buffer": ["buffer", "ph", "buffer_molarity", "volume_ml"]}[self.mode]
        missing = [f for f in need if getattr(self, f) is None]
        if missing:
            raise ValueError(f"{self.mode} mode needs " + ", ".join(missing))
        if (self.mode == "molarity" and self.unit in _CONC and not self.formula
                and not self.molar_mass):
            raise ValueError("molarity mode needs formula or molar_mass for molar units")
        if (self.mode == "dilution" and self.stock_concentration is not None
                and self.target_concentration is not None
                and self.target_concentration > self.stock_concentration):
            raise ValueError("target concentration is above the stock concentration")
        return self


class SolutionStep(ToolOutput):
    label: str
    amount: float
    unit: str


class SerialTube(ToolOutput):
    tube: int
    concentration: float


class SolutionOutput(ToolOutput):
    mode: str
    steps: list[SolutionStep]
    serial: list[SerialTube]
    pka_used: float | None
    base_to_acid_ratio: float | None
    buffer_capacity_mm_per_ph: float | None
    insights: list[str]


def solution_prep(a: SolutionInput) -> SolutionOutput:
    v_ml = a.volume_ml or 0
    steps: list[SolutionStep] = []
    serial: list[SerialTube] = []
    ins: list[str] = []
    pka = ratio = beta = None
    if a.mode == "molarity":
        c = a.target_concentration or 0
        mm = a.molar_mass or (molar_mass(parse_formula(a.formula)) if a.formula else None)
        if a.unit in _CONC:
            assert mm is not None
            grams = c * _CONC[a.unit] * v_ml / 1000 * mm
        elif a.unit == "mg/mL":
            grams = c * v_ml / 1000
        else:
            grams = c / 100 * v_ml
        grams /= a.purity_pct / 100
        steps.append(SolutionStep(label=f"Weigh {a.formula or 'solute'}", amount=_r(grams, 6),
                                  unit="g"))
        steps.append(SolutionStep(label="Dissolve, then make up to volume with solvent",
                                  amount=_r(v_ml, 3), unit="mL"))
        if mm:
            ins.append(f"Molar mass {mm:.3f} g/mol.")
        if a.purity_pct < 100:
            ins.append(f"Mass corrected for {a.purity_pct:g}% purity.")
        if grams < 0.01:
            ins.append(f"{grams * 1000:.2f} mg is hard to weigh accurately: make a 10-100x "
                       "stock and dilute.")
        ins.append("Dissolve in about 80% of the volume, then top up in a volumetric flask.")
    elif a.mode == "dilution":
        c1, c2 = a.stock_concentration or 1, a.target_concentration or 0
        v1 = c2 * v_ml / c1
        steps += [SolutionStep(label="Stock solution", amount=_r(v1, 4), unit="mL"),
                  SolutionStep(label="Diluent", amount=_r(v_ml - v1, 4), unit="mL")]
        ins.append(f"{c1 / c2:.3g}-fold dilution: {v1:.4g} mL stock + {v_ml - v1:.4g} mL "
                   "diluent.")
        if v1 < 0.002:
            ins.append("Under 2 uL of stock is below good pipetting accuracy: dilute in two "
                       "steps.")
    elif a.mode == "serial":
        df, n = a.dilution_factor or 10, a.steps or 1
        transfer = v_ml / (df - 1)
        steps += [SolutionStep(label="Diluent in each tube", amount=_r(v_ml, 4), unit="mL"),
                  SolutionStep(label="Transfer from previous tube", amount=_r(transfer, 4),
                               unit="mL")]
        c = a.stock_concentration or 0
        for i in range(1, n + 1):
            c /= df
            serial.append(SerialTube(tube=i, concentration=float(f"{c:.6g}")))
        ins.append(f"Put {v_ml:g} mL diluent in {n} tubes; move {transfer:.4g} mL along the "
                   f"series, mixing each time. Each tube holds {v_ml:g} mL after the "
                   "transfer out, except the last, which keeps "
                   f"{v_ml + transfer:.4g} mL.")
        ins.append(f"Final tube: {serial[-1].concentration:g} ({df:g}^{n} = {df ** n:.3g}-fold"
                   " total).")
    else:
        assert a.buffer and a.ph is not None and a.buffer_molarity
        p25, dt, acid_n, acid_mw, base_n, base_mw = BUFFERS[a.buffer]
        pka = p25 + dt * (a.temperature_c - 25)
        ratio = 10 ** (a.ph - pka)
        total_mol = a.buffer_molarity * v_ml / 1000
        base_mol = total_mol * ratio / (1 + ratio)
        acid_mol = total_mol - base_mol
        steps += [SolutionStep(label=acid_n, amount=_r(acid_mol * acid_mw, 4), unit="g"),
                  SolutionStep(label=base_n, amount=_r(base_mol * base_mw, 4), unit="g"),
                  SolutionStep(label="Water to final volume", amount=_r(v_ml, 2), unit="mL")]
        if a.buffer == "acetate":
            steps[0] = SolutionStep(label="acetic acid (glacial, 1.049 g/mL)",
                                    amount=_r(acid_mol * acid_mw / 1.049, 4), unit="mL")
        h = 10 ** -a.ph
        ka = 10 ** -pka
        beta = 2.303 * a.buffer_molarity * ka * h / (ka + h) ** 2 * 1000
        ins.append(f"pKa {pka:.2f} at {a.temperature_c:g} C; base:acid ratio {ratio:.3g}.")
        if abs(a.ph - pka) > 1:
            ins.append(f"pH {a.ph:g} is more than 1 unit from the pKa: little buffering "
                       "capacity. Choose a buffer with pKa closer to the target.")
        if a.buffer == "tris" and a.temperature_c != 25:
            ins.append("Tris pH shifts about -0.03 per C: adjust the pH at the temperature "
                       "you will use it.")
        if a.buffer == "phosphate":
            ins.append("Phosphate precipitates with calcium and inhibits some enzymes.")
        ins.append("Ionic-strength effects are ignored: check with a calibrated pH meter and "
                   "adjust with acid or base.")
    return SolutionOutput(mode=a.mode, steps=steps, serial=serial,
                          pka_used=_r(pka, 3) if pka is not None else None,
                          base_to_acid_ratio=_r(ratio, 4) if ratio is not None else None,
                          buffer_capacity_mm_per_ph=_r(beta, 2) if beta is not None else None,
                          insights=ins)


class SolutionPrepTool(Tool[SolutionInput, SolutionOutput]):
    name = "solution_prep"
    description = ("Lab and production solution calculator: mass to weigh for a molar, "
                   "mg/mL or % solution (purity-corrected), C1V1 dilutions, serial dilution "
                   "series, and buffer recipes (acetate, MES, phosphate, HEPES, Tris, "
                   "carbonate) by Henderson-Hasselbalch with temperature-corrected pKa and "
                   "buffer capacity.")
    input_model = SolutionInput
    output_model = SolutionOutput
    category = "chemistry"

    async def run(self, args: SolutionInput, ctx: ToolContext) -> SolutionOutput:
        return solution_prep(args)


# ================================================================ shelf-life predictor
_T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201,
         2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086]


def t975(df: int) -> float:
    return _T975[df - 1] if 1 <= df <= 20 else 1.96 + 2.5 / df


def _linfit(x: list[float], y: list[float]) -> tuple[float, float, float, float, float]:
    """slope, intercept, r2, residual sd, Sxx."""
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    if sxx == 0:
        raise ToolError("Need at least two different times (or temperatures) to fit.",
                        code="invalid_arguments")
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y, strict=True))
    b = sxy / sxx
    a0 = my - b * mx
    ss_res = sum((yi - a0 - b * xi) ** 2 for xi, yi in zip(x, y, strict=True))
    ss_tot = sum((yi - my) ** 2 for yi in y)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 1.0
    sd = math.sqrt(ss_res / (n - 2)) if n > 2 else 0.0
    return b, a0, r2, sd, sxx


class StabilityPoint(ToolInput):
    temperature_c: float = Field(ge=-80, le=150, description="Storage temperature, C.")
    time: float = Field(ge=0, le=1e5, description="Time on stability, in time_unit.")
    value: float = Field(gt=0, le=1e6, description="Measured attribute, e.g. assay % of "
                                                   "label claim.")


class ShelfInput(ToolInput):
    observations: list[StabilityPoint] = Field(min_length=3, max_length=2000,
                                               description="Stability results at one or "
                                                           "more temperatures.")
    spec_limit: float = Field(gt=0, le=1e6, description="Lowest acceptable value, e.g. 90 "
                                                        "(% of label claim).")
    storage_temperature_c: float = Field(default=25, ge=-80, le=60,
                                         description="Intended storage temperature, C.")
    order: Literal["auto", "zero", "first"] = Field(default="auto",
                                                    description="Kinetic order; auto picks "
                                                                "the better fit.")
    q10: float = Field(default=2, ge=1, le=10, description="Rate increase per 10 C, used "
                                                           "only if data come from one "
                                                           "temperature.")
    time_unit: str = Field(default="months", max_length=20, description="Unit label.")


class TempFit(ToolOutput):
    temperature_c: float
    points: int
    rate_constant: float
    initial_value: float
    r_squared: float
    time_to_limit: float | None


class ShelfOutput(ToolOutput):
    order: Literal["zero", "first"]
    fits: list[TempFit]
    activation_energy_kj_mol: float | None
    q10_at_storage: float | None
    rate_at_storage: float
    shelf_life: float | None
    shelf_life_conservative: float | None
    shelf_life_by_zone: dict[str, float | None]
    insights: list[str]


def _fits(groups: dict[float, list[StabilityPoint]], order: str) -> list[TempFit]:
    out = []
    for t, pts in sorted(groups.items()):
        xs = [p.time for p in pts]
        ys = [p.value if order == "zero" else math.log(p.value) for p in pts]
        b, a0, r2, _sd, _ = _linfit(xs, ys)
        c0 = a0 if order == "zero" else math.exp(a0)
        out.append(TempFit(temperature_c=t, points=len(pts), rate_constant=-b,
                           initial_value=c0, r_squared=r2, time_to_limit=None))
    return out


def _t_limit(k: float, c0: float, spec: float, order: str) -> float | None:
    if k <= 0 or c0 <= spec:
        return None if k <= 0 else 0.0
    return (c0 - spec) / k if order == "zero" else math.log(c0 / spec) / k


def predict_shelf_life(a: ShelfInput) -> ShelfOutput:
    groups: dict[float, list[StabilityPoint]] = defaultdict(list)
    for p in a.observations:
        groups[p.temperature_c].append(p)
    groups = {t: pts for t, pts in groups.items() if len({p.time for p in pts}) >= 2}
    if not groups:
        raise ToolError("Each temperature needs results at two or more times.",
                        code="invalid_arguments")
    if a.order == "auto":
        zero_fits, first_fits = _fits(groups, "zero"), _fits(groups, "first")
        order: Literal["zero", "first"] = (
            "first" if sum(x.r_squared for x in first_fits)
            > sum(x.r_squared for x in zero_fits) else "zero")
        fits = first_fits if order == "first" else zero_fits
    else:
        order = a.order
        fits = _fits(groups, order)
    c0 = sum(f.initial_value for f in fits) / len(fits)
    for f in fits:
        f.time_to_limit = _t_limit(f.rate_constant, f.initial_value, a.spec_limit, order)
    ins: list[str] = []
    pos = [f for f in fits if f.rate_constant > 0]
    ts = a.storage_temperature_c + 273.15
    ea = q10s = None
    k_hi = None
    if len(pos) >= 2:
        x = [1 / (f.temperature_c + 273.15) for f in pos]
        y = [math.log(f.rate_constant) for f in pos]
        b, a0, r2, sd, sxx = _linfit(x, y)
        ea = -b * R_GAS / 1000
        x0 = 1 / ts
        lnk = a0 + b * x0
        k = math.exp(lnk)
        if len(pos) >= 3 and sd > 0:
            mx = sum(x) / len(x)
            se = sd * math.sqrt(1 / len(x) + (x0 - mx) ** 2 / sxx)
            k_hi = math.exp(lnk + t975(len(x) - 2) * se)
        q10s = math.exp(-b * (1 / ts - 1 / (ts + 10)))
        ins.append(f"Arrhenius fit over {len(pos)} temperatures: Ea {ea:.0f} kJ/mol "
                   f"(R2 {r2:.3f}), Q10 {q10s:.2f} around {a.storage_temperature_c:g} C.")
        if ea < 40 or ea > 200:
            ins.append("Ea outside the usual 50-150 kJ/mol range: the mechanism may change "
                       "with temperature; treat the extrapolation with caution.")
    elif pos:
        ref = pos[0]
        k = ref.rate_constant * a.q10 ** ((a.storage_temperature_c - ref.temperature_c) / 10)
        ins.append(f"Data from one temperature: storage rate scaled with Q10 = {a.q10:g} "
                   "(an assumption; add a second temperature to measure it).")
    else:
        k = 0.0
        ins.append("No measurable degradation at any temperature: the shelf life is longer "
                   "than the study; keep testing.")

    def life(kk: float | None) -> float | None:
        return _t_limit(kk, c0, a.spec_limit, order) if kk else None

    sl = life(k)
    zones: dict[str, float | None] = {}
    for label, tc in (("refrigerated 5 C", 5.0), ("zone II 25 C", 25.0),
                      ("zone IV 30 C", 30.0)):
        if ea is not None:
            kz = k * math.exp(-ea * 1000 / R_GAS * (1 / (tc + 273.15) - 1 / ts))
        elif k:
            kz = k * a.q10 ** ((tc - a.storage_temperature_c) / 10)
        else:
            kz = 0.0
        lz = life(kz)
        zones[label] = _r(lz, 1) if lz is not None else None
    u = a.time_unit
    if sl is not None:
        ins.insert(0, f"Predicted shelf life at {a.storage_temperature_c:g} C: {sl:.1f} {u} "
                      f"({order}-order, from {c0:.4g} down to {a.spec_limit:g}).")
    slc = life(k_hi) if k_hi else None
    if slc is not None:
        ins.append(f"With the 95% upper bound on the rate, {slc:.1f} {u}: label the "
                   "conservative figure until real-time data confirm it.")
    weak = [f for f in fits if f.r_squared < 0.8 and f.points >= 3]
    if weak:
        ins.append("Poor fit at " + ", ".join(f"{f.temperature_c:g} C" for f in weak)
                   + ": noisy data or a different kinetic order.")
    ins.append("Accelerated data support but do not replace real-time stability (ICH Q1A / "
               "Q1E limit extrapolation beyond the observed period).")
    for f in fits:
        f.rate_constant = float(f"{f.rate_constant:.6g}")
        f.initial_value = _r(f.initial_value, 4)
        f.r_squared = _r(f.r_squared, 4)
        f.time_to_limit = _r(f.time_to_limit, 2) if f.time_to_limit is not None else None
    return ShelfOutput(order=order, fits=fits,
                       activation_energy_kj_mol=_r(ea, 1) if ea is not None else None,
                       q10_at_storage=_r(q10s, 3) if q10s is not None else None,
                       rate_at_storage=float(f"{k:.6g}"),
                       shelf_life=_r(sl, 2) if sl is not None else None,
                       shelf_life_conservative=_r(slc, 2) if slc is not None else None,
                       shelf_life_by_zone=zones, insights=ins)


class ShelfLifePredictorTool(Tool[ShelfInput, ShelfOutput]):
    name = "shelf_life_predictor"
    description = ("Predict product shelf life from accelerated stability data (drugs, "
                   "food, cosmetics, chemicals): zero- or first-order degradation fits per "
                   "temperature, Arrhenius activation energy, Q10, shelf life at the "
                   "storage temperature with a conservative 95% bound, and shelf lives for "
                   "refrigerated and ICH climatic zones.")
    input_model = ShelfInput
    output_model = ShelfOutput
    category = "chemistry"

    async def run(self, args: ShelfInput, ctx: ToolContext) -> ShelfOutput:
        return predict_shelf_life(args)


# =========================================================== green chemistry scorecard
# Simplified from the CHEM21 solvent selection guide (Prat et al., Green Chem. 2016).
SOLVENTS: dict[str, tuple[str, str | None]] = {
    "water": ("recommended", None), "ethanol": ("recommended", None),
    "methanol": ("recommended", None), "isopropanol": ("recommended", None),
    "n-butanol": ("recommended", None), "t-butanol": ("recommended", None),
    "ethyl acetate": ("recommended", None), "isopropyl acetate": ("recommended", None),
    "n-butyl acetate": ("recommended", None), "acetone": ("recommended", None),
    "anisole": ("recommended", None), "mek": ("recommended", None),
    "2-methf": ("problematic", None), "heptane": ("problematic", None),
    "cyclohexane": ("problematic", "heptane"), "toluene": ("problematic", "anisole"),
    "xylene": ("problematic", "anisole"), "acetonitrile": ("problematic", "acetone or "
                                                           "ethanol"),
    "thf": ("problematic", "2-MeTHF"), "dmso": ("problematic", None),
    "mtbe": ("problematic", None), "acetic acid": ("problematic", None),
    "dichloromethane": ("hazardous", "ethyl acetate or 2-MeTHF"),
    "dmf": ("hazardous", "DMSO, Cyrene or N-butylpyrrolidinone"),
    "nmp": ("hazardous", "DMSO or N-butylpyrrolidinone"),
    "dmac": ("hazardous", "DMSO"), "1,4-dioxane": ("hazardous", "2-MeTHF"),
    "diethyl ether": ("hazardous", "2-MeTHF or MTBE"), "hexane": ("hazardous", "heptane"),
    "pentane": ("hazardous", "heptane"), "dme": ("hazardous", "2-MeTHF"),
    "chloroform": ("highly hazardous", "ethyl acetate or 2-MeTHF"),
    "benzene": ("highly hazardous", "toluene or anisole"),
    "carbon tetrachloride": ("highly hazardous", "heptane"),
    "1,2-dichloroethane": ("highly hazardous", "ethyl acetate"),
    "nitromethane": ("highly hazardous", None),
}
_SOLVENT_ALIAS = {"dcm": "dichloromethane", "methylene chloride": "dichloromethane",
                  "ipa": "isopropanol", "2-propanol": "isopropanol", "etoh": "ethanol",
                  "meoh": "methanol", "etoac": "ethyl acetate", "methyl ethyl ketone": "mek",
                  "2-butanone": "mek", "2-methyltetrahydrofuran": "2-methf",
                  "tetrahydrofuran": "thf", "dimethylformamide": "dmf",
                  "n,n-dimethylformamide": "dmf", "dimethyl sulfoxide": "dmso",
                  "n-methyl-2-pyrrolidone": "nmp", "n-methylpyrrolidone": "nmp",
                  "dimethylacetamide": "dmac", "dioxane": "1,4-dioxane", "ether": "diethyl "
                  "ether", "n-hexane": "hexane", "n-heptane": "heptane", "mecn": "acetonitrile",
                  "dimethoxyethane": "dme", "dce": "1,2-dichloroethane", "ccl4": "carbon "
                  "tetrachloride", "methyl tert-butyl ether": "mtbe"}


def solvent_class(name: str) -> tuple[str | None, str | None, str]:
    key = name.strip().lower()
    key = _SOLVENT_ALIAS.get(key, key)
    cls, sub = SOLVENTS.get(key, (None, None))
    return cls, sub, key


class Material(ToolInput):
    name: str = Field(min_length=1, max_length=80, description="Material name.")
    mass_kg: float = Field(gt=0, le=1e9, description="Mass used per batch, kg.")
    role: Literal["reactant", "reagent", "catalyst", "solvent", "workup", "water"] = Field(
        description="Role in the process.")
    recycled_pct: float = Field(default=0, ge=0, le=100, description="Share recovered and "
                                                                     "reused, %.")


class GreenInput(ToolInput):
    process_name: str = Field(min_length=1, max_length=100, description="Process or step "
                                                                        "name.")
    product_mass_kg: float = Field(gt=0, le=1e9, description="Product isolated per batch, "
                                                             "kg.")
    materials: list[Material] = Field(min_length=1, max_length=100,
                                      description="Every input per batch, including "
                                                  "solvents and water.")
    atom_economy_pct: float | None = Field(default=None, gt=0, le=100,
                                           description="Atom economy, % (from "
                                                       "reaction_stoichiometry), optional.")
    energy_kwh: float | None = Field(default=None, ge=0, le=1e9, description="Energy per "
                                     "batch, kWh, optional.")
    industry: Literal["pharma", "fine_chemicals", "bulk_chemicals", "oil_refining"] = Field(
        default="fine_chemicals", description="Sector, for E-factor benchmarks.")
    waste_disposal_cost_per_kg: float = Field(default=0, ge=0, le=1e4,
                                              description="Disposal cost per kg of waste, "
                                                          "optional.")


class SolventRow(ToolOutput):
    name: str
    mass_kg: float
    classification: str
    substitute: str | None


class GreenOutput(ToolOutput):
    pmi: float
    e_factor: float
    e_factor_excluding_water: float
    solvent_intensity: float
    solvent_share_pct: float
    solvents: list[SolventRow]
    benchmark: str
    score: int
    grade: str
    waste_kg: float
    waste_cost: float
    energy_kwh_per_kg: float | None
    insights: list[str]


_BENCH = {"oil_refining": (0.1, "<0.1"), "bulk_chemicals": (5, "<1-5"),
          "fine_chemicals": (50, "5-50"), "pharma": (100, "25-100+")}


def green_score(a: GreenInput) -> GreenOutput:
    p = a.product_mass_kg
    net = [m.mass_kg * (1 - m.recycled_pct / 100) for m in a.materials]
    total = sum(net)
    water = sum(n for m, n in zip(a.materials, net, strict=True) if m.role == "water"
                or solvent_class(m.name)[2] == "water")
    solv = sum(n for m, n in zip(a.materials, net, strict=True) if m.role == "solvent")
    pmi = total / p
    ef = max(0.0, total - p) / p
    ef_nw = max(0.0, total - water - p) / p
    rows: list[SolventRow] = []
    penalty = 0.0
    for m, n in zip(a.materials, net, strict=True):
        if m.role not in ("solvent", "workup", "water"):
            continue
        cls, sub, _ = solvent_class(m.name)
        if cls is None and m.role == "water":
            cls = "recommended"
        rows.append(SolventRow(name=m.name, mass_kg=_r(n, 3),
                               classification=cls or "not in guide", substitute=sub))
        weight = {"recommended": 0, "problematic": 0.4, "hazardous": 1.0,
                  "highly hazardous": 1.5}.get(cls or "", 0.3)
        penalty += weight * n
    solv_total = sum(r.mass_kg for r in rows) or 1.0
    bench_v, bench_s = _BENCH[a.industry]
    # Score: E-factor vs sector (45), solvent hazard (30), atom economy (15), recycling (10)
    ef_pts = 45 * max(0.0, min(1.0, 1 - math.log10(max(ef_nw, 1e-3) / bench_v + 1) / 1.0))
    sol_pts = 30 * max(0.0, 1 - penalty / solv_total / 1.0)
    ae_pts = 15 * (a.atom_economy_pct / 100 if a.atom_economy_pct else 0.5)
    gross = sum(m.mass_kg for m in a.materials)
    rec_pts = 10 * (1 - total / gross) / 0.5 if gross else 0
    score = round(min(100.0, ef_pts + sol_pts + ae_pts + min(10.0, rec_pts)))
    grade = "A" if score >= 80 else "B" if score >= 65 else "C" if score >= 50 else \
        "D" if score >= 35 else "E"
    waste = max(0.0, total - p)
    ins = [f"{a.process_name}: PMI {pmi:.1f} kg in per kg product, E-factor {ef:.1f} "
           f"({ef_nw:.1f} excluding water). {a.industry.replace('_', ' ')} typically "
           f"{bench_s}."]
    if total and solv / total > 0.5:
        ins.append(f"Solvents are {solv / total * 100:.0f}% of the mass in: recovery and "
                   "reuse is the biggest lever.")
    worst = sorted((r for r in rows if r.classification in ("hazardous", "highly hazardous")),
                   key=lambda r: -r.mass_kg)
    for r in worst[:3]:
        ins.append(f"Replace {r.name} ({r.classification})"
                   + (f" with {r.substitute}" if r.substitute else "") + ".")
    unknown = [r.name for r in rows if r.classification == "not in guide"]
    if unknown:
        ins.append("Not in the solvent guide (scored as moderate): " + ", ".join(unknown[:5])
                   + ".")
    big = max(zip(a.materials, net, strict=True), key=lambda mn: mn[1])
    ins.append(f"Largest input: {big[0].name} ({big[1]:,.1f} kg per batch).")
    if a.waste_disposal_cost_per_kg:
        ins.append(f"Waste disposal about {waste * a.waste_disposal_cost_per_kg:,.0f} per "
                   f"batch ({waste * a.waste_disposal_cost_per_kg / p:,.2f} per kg product).")
    return GreenOutput(pmi=_r(pmi, 2), e_factor=_r(ef, 2), e_factor_excluding_water=_r(ef_nw, 2),
                       solvent_intensity=_r(solv / p, 2),
                       solvent_share_pct=_r(solv / total * 100, 1) if total else 0.0,
                       solvents=rows, benchmark=f"{a.industry}: E-factor {bench_s}",
                       score=score, grade=grade, waste_kg=_r(waste, 2),
                       waste_cost=_r(waste * a.waste_disposal_cost_per_kg, 2),
                       energy_kwh_per_kg=_r(a.energy_kwh / p, 2) if a.energy_kwh is not None
                       else None, insights=ins)


class GreenChemistryScorecardTool(Tool[GreenInput, GreenOutput]):
    name = "green_chemistry_scorecard"
    description = ("Score a chemical process for sustainability: process mass intensity "
                   "(PMI), E-factor with and without water against sector benchmarks, "
                   "solvent intensity, CHEM21-style solvent classes with greener "
                   "substitutes, recycling credit, waste cost and an A-E grade.")
    input_model = GreenInput
    output_model = GreenOutput
    category = "chemistry"

    async def run(self, args: GreenInput, ctx: ToolContext) -> GreenOutput:
        return green_score(args)


# ============================================================ chemical storage planner
Hazard = Literal["flammable", "oxidizer", "corrosive_acid", "corrosive_base", "toxic",
                 "water_reactive", "pyrophoric", "compressed_gas", "organic_peroxide",
                 "environmental", "none"]
KNOWN_HAZARDS: dict[str, list[str]] = {
    "acetone": ["flammable"], "ethanol": ["flammable"], "methanol": ["flammable", "toxic"],
    "isopropanol": ["flammable"], "toluene": ["flammable", "toxic"],
    "hexane": ["flammable", "toxic"], "heptane": ["flammable"],
    "ethyl acetate": ["flammable"], "diethyl ether": ["flammable"],
    "acetonitrile": ["flammable", "toxic"], "thf": ["flammable"],
    "dichloromethane": ["toxic"], "chloroform": ["toxic"],
    "hydrochloric acid": ["corrosive_acid"], "sulfuric acid": ["corrosive_acid"],
    "nitric acid": ["corrosive_acid", "oxidizer"], "phosphoric acid": ["corrosive_acid"],
    "acetic acid": ["corrosive_acid", "flammable"], "hydrofluoric acid":
    ["corrosive_acid", "toxic"], "formic acid": ["corrosive_acid", "flammable"],
    "perchloric acid": ["corrosive_acid", "oxidizer"],
    "sodium hydroxide": ["corrosive_base"], "potassium hydroxide": ["corrosive_base"],
    "ammonia solution": ["corrosive_base", "toxic"], "ammonium hydroxide":
    ["corrosive_base", "toxic"],
    "hydrogen peroxide": ["oxidizer", "corrosive_acid"], "sodium hypochlorite":
    ["oxidizer", "corrosive_base"], "bleach": ["oxidizer", "corrosive_base"],
    "potassium permanganate": ["oxidizer", "environmental"], "sodium nitrate": ["oxidizer"],
    "ammonium nitrate": ["oxidizer"], "potassium nitrate": ["oxidizer"],
    "calcium hypochlorite": ["oxidizer", "corrosive_base"],
    "sodium metal": ["water_reactive", "flammable"], "sodium": ["water_reactive",
                                                                "flammable"],
    "potassium": ["water_reactive", "flammable"], "lithium": ["water_reactive",
                                                              "flammable"],
    "calcium carbide": ["water_reactive"], "sodium hydride": ["water_reactive",
                                                              "flammable"],
    "lithium aluminium hydride": ["water_reactive", "flammable"],
    "n-butyllithium": ["pyrophoric", "water_reactive", "flammable"],
    "hydrogen": ["compressed_gas", "flammable"], "nitrogen": ["compressed_gas"],
    "oxygen": ["compressed_gas", "oxidizer"], "argon": ["compressed_gas"],
    "carbon dioxide": ["compressed_gas"], "acetylene": ["compressed_gas", "flammable"],
    "propane": ["compressed_gas", "flammable"],
    "benzoyl peroxide": ["organic_peroxide", "oxidizer"],
    "copper sulfate": ["toxic", "environmental"], "sodium chloride": ["none"],
    "glucose": ["none"], "citric acid": ["none"], "sodium bicarbonate": ["none"],
    "formaldehyde": ["toxic", "flammable"], "phenol": ["toxic", "corrosive_acid"],
    "mercury": ["toxic", "environmental"], "sodium cyanide": ["toxic", "environmental"],
}
# Storage group in priority order: the first matching class decides the cabinet.
_GROUPS = [("pyrophoric", "Pyrophorics: inert-atmosphere storage, isolated"),
           ("water_reactive", "Water-reactives: dry, isolated cabinet, no sprinklers above"),
           ("organic_peroxide", "Organic peroxides: dedicated cool cabinet"),
           ("compressed_gas", "Gas cylinders: chained upright, separated by gas type"),
           ("oxidizer", "Oxidizers: separate cabinet, away from flammables and organics"),
           ("flammable", "Flammables: rated flammable-liquid cabinet"),
           ("corrosive_acid", "Acids: acid cabinet with secondary containment"),
           ("corrosive_base", "Bases: base cabinet with secondary containment"),
           ("toxic", "Toxics: locked, ventilated cabinet"),
           ("environmental", "General storage with spill containment"),
           ("none", "General storage")]
_INCOMPATIBLE = [
    ("corrosive_acid", "corrosive_base", "violent neutralisation, heat and spattering"),
    ("oxidizer", "flammable", "fire or explosion"),
    ("oxidizer", "organic_peroxide", "accelerated decomposition"),
    ("oxidizer", "pyrophoric", "fire"),
    ("water_reactive", "corrosive_acid", "flammable gas and heat"),
    ("water_reactive", "corrosive_base", "reaction with water in aqueous solutions"),
    ("pyrophoric", "flammable", "ignition source for flammables"),
    ("corrosive_acid", "toxic", "acids can release toxic gases from some salts "
                                "(e.g. cyanides, sulfides)"),
    ("organic_peroxide", "flammable", "fire"),
    ("organic_peroxide", "corrosive_acid", "violent decomposition"),
]


class StoredChemical(ToolInput):
    name: str = Field(min_length=1, max_length=80, description="Chemical name.")
    location: str = Field(default="main store", max_length=60,
                          description="Room, cabinet or shelf where it is kept now.")
    quantity: float = Field(default=0, ge=0, le=1e9, description="Quantity held (kg or L), "
                                                                 "optional.")
    hazard_classes: list[Hazard] = Field(default_factory=list, max_length=6,
                                         description="Hazard classes from the SDS; "
                                                     "inferred for common chemicals if "
                                                     "empty.")


class StorageInput(ToolInput):
    chemicals: list[StoredChemical] = Field(min_length=1, max_length=500,
                                            description="Inventory to check.")
    flammable_cabinet_limit: float = Field(default=110, gt=0, le=10000,
                                           description="Flammable-liquid limit per cabinet "
                                                       "in the same unit as quantity "
                                                       "(e.g. 110 L ~ 30 gal).")


class ChemicalPlan(ToolOutput):
    name: str
    hazard_classes: list[str]
    inferred: bool
    storage_group: str
    location: str


class Conflict(ToolOutput):
    location: str
    chemical_a: str
    chemical_b: str
    risk: str


class StorageOutput(ToolOutput):
    chemicals: list[ChemicalPlan]
    groups: dict[str, list[str]]
    conflicts: list[Conflict]
    unknown: list[str]
    flammable_quantity_by_location: dict[str, float]
    insights: list[str]


def plan_storage(a: StorageInput) -> StorageOutput:
    plans: list[ChemicalPlan] = []
    unknown: list[str] = []
    for c in a.chemicals:
        hz: list[str] = list(c.hazard_classes)
        inferred = False
        if not hz:
            hz = KNOWN_HAZARDS.get(c.name.strip().lower(), [])
            inferred = bool(hz)
            if not hz:
                unknown.append(c.name)
        group = next((g for k, g in _GROUPS if k in hz), "Unclassified: check the SDS")
        plans.append(ChemicalPlan(name=c.name, hazard_classes=hz, inferred=inferred,
                                  storage_group=group, location=c.location))
    conflicts: list[Conflict] = []
    by_loc: dict[str, list[ChemicalPlan]] = defaultdict(list)
    for p in plans:
        by_loc[p.location].append(p)
    for loc, items in by_loc.items():
        for i, x in enumerate(items):
            for y in items[i + 1:]:
                for h1, h2, risk in _INCOMPATIBLE:
                    if ((h1 in x.hazard_classes and h2 in y.hazard_classes)
                            or (h2 in x.hazard_classes and h1 in y.hazard_classes)):
                        if x.name == y.name:
                            continue
                        conflicts.append(Conflict(location=loc, chemical_a=x.name,
                                                  chemical_b=y.name, risk=risk))
                        break
    groups: dict[str, list[str]] = defaultdict(list)
    for p in plans:
        groups[p.storage_group].append(p.name)
    flam: dict[str, float] = defaultdict(float)
    for c, p in zip(a.chemicals, plans, strict=True):
        if "flammable" in p.hazard_classes and "compressed_gas" not in p.hazard_classes:
            flam[c.location] += c.quantity
    ins = [f"{len(plans)} chemicals in {len(groups)} storage groups across {len(by_loc)} "
           "location(s)."]
    if conflicts:
        ins.append(f"{len(conflicts)} incompatible pair(s) share a location: separate them "
                   "first (see conflicts).")
    else:
        ins.append("No incompatible pairs share a location.")
    over = {k: v for k, v in flam.items() if v > a.flammable_cabinet_limit}
    for loc, q in over.items():
        ins.append(f"{loc}: {q:g} of flammable liquids exceeds one cabinet's "
                   f"{a.flammable_cabinet_limit:g} limit: split across cabinets or reduce "
                   "stock.")
    if unknown:
        ins.append("Hazards unknown for " + ", ".join(unknown[:8])
                   + ": add classes from their safety data sheets.")
    ins.append("A screening aid only: the safety data sheet, local fire code and your "
               "safety officer decide final storage.")
    return StorageOutput(chemicals=plans, groups=dict(groups), conflicts=conflicts,
                         unknown=unknown,
                         flammable_quantity_by_location={k: _r(v, 2) for k, v in flam.items()},
                         insights=ins)


class ChemicalStoragePlannerTool(Tool[StorageInput, StorageOutput]):
    name = "chemical_storage_planner"
    description = ("Plan safe chemical storage for a lab, warehouse or plant: assign each "
                   "chemical to a storage group from its hazard classes (inferred for common "
                   "chemicals), find incompatible pairs kept in the same location (acids / "
                   "bases, oxidizers / flammables, water-reactives...) and flag flammable "
                   "quantities over the cabinet limit.")
    input_model = StorageInput
    output_model = StorageOutput
    category = "chemistry"

    async def run(self, args: StorageInput, ctx: ToolContext) -> StorageOutput:
        return plan_storage(args)


# ===================================================================== compound lookup
PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{}/property/{}/JSON"
_PROPS = ("MolecularFormula,MolecularWeight,ExactMass,IUPACName,InChIKey,XLogP,TPSA,"
          "HBondDonorCount,HBondAcceptorCount,RotatableBondCount,HeavyAtomCount,Charge")


class CompoundInput(ToolInput):
    names: list[str] = Field(min_length=1, max_length=10,
                             description="Compound names, e.g. ['caffeine', 'ibuprofen'].")

    @field_validator("names")
    @classmethod
    def _n(cls, v: list[str]) -> list[str]:
        out = []
        for s in v:
            s = s.strip()
            if not 1 <= len(s) <= 100 or not re.fullmatch(r"[\w\s,().'+\-\[\]]+", s):
                raise ValueError(f"'{s[:40]}' is not a valid compound name")
            out.append(s)
        return out


class CompoundRow(ToolOutput):
    query: str
    found: bool
    cid: int | None
    iupac_name: str | None
    formula: str | None
    molecular_weight: float | None
    exact_mass: float | None
    inchikey: str | None
    xlogp: float | None
    tpsa: float | None
    h_bond_donors: int | None
    h_bond_acceptors: int | None
    rotatable_bonds: int | None
    lipinski_violations: int | None
    veber_pass: bool | None
    url: str | None


class CompoundOutput(ToolOutput):
    compounds: list[CompoundRow]
    source: str
    insights: list[str]


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def compound_row(query: str, p: dict[str, Any] | None) -> CompoundRow:
    if not p:
        return CompoundRow(query=query, found=False, cid=None, iupac_name=None, formula=None,
                           molecular_weight=None, exact_mass=None, inchikey=None, xlogp=None,
                           tpsa=None, h_bond_donors=None, h_bond_acceptors=None,
                           rotatable_bonds=None, lipinski_violations=None, veber_pass=None,
                           url=None)
    mw, xl, tpsa = _num(p.get("MolecularWeight")), _num(p.get("XLogP")), _num(p.get("TPSA"))
    hbd, hba = p.get("HBondDonorCount"), p.get("HBondAcceptorCount")
    rot = p.get("RotatableBondCount")
    viol = None
    if mw is not None and hbd is not None and hba is not None:
        viol = sum([mw > 500, (xl or 0) > 5, hbd > 5, hba > 10])
    veber = (rot <= 10 and tpsa <= 140) if rot is not None and tpsa is not None else None
    cid = p.get("CID")
    return CompoundRow(query=query, found=True, cid=cid,
                       iupac_name=str(p.get("IUPACName") or "")[:300] or None,
                       formula=p.get("MolecularFormula"), molecular_weight=mw,
                       exact_mass=_num(p.get("ExactMass")), inchikey=p.get("InChIKey"),
                       xlogp=xl, tpsa=tpsa, h_bond_donors=hbd, h_bond_acceptors=hba,
                       rotatable_bonds=rot, lipinski_violations=viol, veber_pass=veber,
                       url=f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}" if cid else None)


class CompoundLookupTool(Tool[CompoundInput, CompoundOutput]):
    name = "compound_lookup"
    description = ("Look up chemical compounds by name in PubChem (NIH, public): formula, "
                   "molecular weight, exact mass, IUPAC name, InChIKey, logP, polar surface "
                   "area, H-bond donors and acceptors, and Lipinski rule-of-five and Veber "
                   "screens for formulation and drug-likeness.")
    input_model = CompoundInput
    output_model = CompoundOutput
    category = "chemistry"
    timeout_s = 20.0
    max_retries = 1

    async def run(self, args: CompoundInput, ctx: ToolContext) -> CompoundOutput:
        async def one(name: str) -> CompoundRow:
            url = PUBCHEM.format(quote(name, safe=""), _PROPS)
            try:
                data = await fetch_json(ctx, url, service="PubChem")
            except ToolError as exc:
                if exc.code == "not_found":
                    return compound_row(name, None)
                raise
            props = (data or {}).get("PropertyTable", {}).get("Properties") or []
            return compound_row(name, props[0] if props else None)

        sem = asyncio.Semaphore(3)  # PubChem asks for at most 5 requests per second

        async def limited(name: str) -> CompoundRow:
            async with sem:
                return await one(name)

        rows = list(await asyncio.gather(*(limited(n) for n in args.names)))
        found = [r for r in rows if r.found]
        ins: list[str] = []
        if not found:
            ins.append("No compound matched; try the common or IUPAC name.")
        for r in found:
            note = f"{r.query}: {r.formula}, {r.molecular_weight:g} g/mol"
            if r.lipinski_violations is not None:
                note += (", passes Lipinski's rule of five" if r.lipinski_violations <= 1
                         else f", {r.lipinski_violations} Lipinski violations "
                              "(poor oral absorption likely)")
            ins.append(note + ".")
        missing = [r.query for r in rows if not r.found]
        if missing and found:
            ins.append("Not found: " + ", ".join(missing) + ".")
        ins.append("Source: PubChem. Check the safety data sheet for hazards before "
                   "handling.")
        return CompoundOutput(compounds=rows, source="PubChem PUG REST (NIH)", insights=ins)
