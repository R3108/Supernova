"""Physics and engineering tools for energy, facilities, manufacturing and quality teams.

Deterministic Python with NumPy (Monte Carlo and beam integration).

| tool                    | technique                                                            |
|-------------------------|----------------------------------------------------------------------|
| unit_converter          | dimensional analysis over SI base dimensions, prefixes, compound     |
|                         | units (kW*h, J/(kg*K), psi), affine temperatures                     |
| measurement_uncertainty | GUM law of propagation (numeric sensitivity coefficients), Welch-    |
|                         | Satterthwaite, Monte Carlo (GUM Supplement 1) check                  |
| solar_pv_designer       | PV sizing, performance ratio, degradation, NPV / IRR / LCOE, CO2     |
| battery_storage_sizer   | greedy price-arbitrage + solar self-consumption dispatch, peak       |
|                         | shaving, cycle life, NPV per candidate size                          |
| building_energy_audit   | fabric UA + ventilation heat loss, degree-day energy, upgrades with  |
|                         | payback, heat-pump switch                                            |
| pipe_flow_calculator    | Darcy-Weisbach with Colebrook friction, fittings, pump power and     |
|                         | annual energy cost per pipe size                                     |
| beam_calculator         | statics + numerical double integration: shear, moment, deflection,   |
|                         | stress utilisation for simply supported, cantilever, fixed beams     |
"""

from __future__ import annotations

import ast
import math
import re
from typing import Any, Literal

import numpy as np
from pydantic import Field, field_validator, model_validator

from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput

G = 9.80665


def _r(x: float, n: int = 2) -> float:
    return round(x, n)


def _sig(x: float, n: int = 6) -> float:
    return float(f"{x:.{n}g}")


def _irr(flows: list[float]) -> float | None:
    def npv(r: float) -> float:
        return sum(cf / (1 + r) ** t for t, cf in enumerate(flows))

    lo, hi = -0.99, 1.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def _payback(flows: list[float]) -> float | None:
    cum = flows[0]
    for t in range(1, len(flows)):
        prev = cum
        cum += flows[t]
        if cum >= 0 > prev:
            return t - 1 + (-prev / flows[t] if flows[t] else 0)
    return None if cum < 0 else 0.0


# ======================================================================= unit converter
Dims = tuple[int, int, int, int, int, int, int]  # m kg s A K mol cd
_BASE_NAMES = ("m", "kg", "s", "A", "K", "mol", "cd")


def _d(m: int = 0, kg: int = 0, s: int = 0, a: int = 0, k: int = 0, mol: int = 0,
       cd: int = 0) -> Dims:
    return (m, kg, s, a, k, mol, cd)


# name -> (factor to SI, dimensions, accepts SI prefixes)
UNITS: dict[str, tuple[float, Dims, bool]] = {
    "m": (1, _d(m=1), True), "in": (0.0254, _d(m=1), False), "ft": (0.3048, _d(m=1), False),
    "yd": (0.9144, _d(m=1), False), "mi": (1609.344, _d(m=1), False),
    "nmi": (1852, _d(m=1), False), "angstrom": (1e-10, _d(m=1), False),
    "g": (1e-3, _d(kg=1), True), "lb": (0.45359237, _d(kg=1), False),
    "oz": (0.028349523125, _d(kg=1), False), "t": (1000, _d(kg=1), True),
    "tonne": (1000, _d(kg=1), False), "ton": (907.18474, _d(kg=1), False),
    "s": (1, _d(s=1), True), "min": (60, _d(s=1), False), "h": (3600, _d(s=1), False),
    "hr": (3600, _d(s=1), False), "d": (86400, _d(s=1), False),
    "day": (86400, _d(s=1), False), "wk": (604800, _d(s=1), False),
    "yr": (31557600, _d(s=1), False), "A": (1, _d(a=1), True), "K": (1, _d(k=1), True),
    "mol": (1, _d(mol=1), True), "cd": (1, _d(cd=1), True),
    "ha": (1e4, _d(m=2), False), "acre": (4046.8564224, _d(m=2), False),
    "L": (1e-3, _d(m=3), True), "l": (1e-3, _d(m=3), True),
    "gal": (3.785411784e-3, _d(m=3), False), "bbl": (0.158987294928, _d(m=3), False),
    "N": (1, _d(m=1, kg=1, s=-2), True), "lbf": (4.4482216152605, _d(m=1, kg=1, s=-2), False),
    "kgf": (9.80665, _d(m=1, kg=1, s=-2), False), "dyn": (1e-5, _d(m=1, kg=1, s=-2), False),
    "J": (1, _d(m=2, kg=1, s=-2), True), "cal": (4.184, _d(m=2, kg=1, s=-2), True),
    "Wh": (3600, _d(m=2, kg=1, s=-2), True), "BTU": (1055.05585262, _d(m=2, kg=1, s=-2), False),
    "eV": (1.602176634e-19, _d(m=2, kg=1, s=-2), True), "erg": (1e-7, _d(m=2, kg=1, s=-2), False),
    "therm": (1.05480400e8, _d(m=2, kg=1, s=-2), False),
    "W": (1, _d(m=2, kg=1, s=-3), True), "hp": (745.69987158227, _d(m=2, kg=1, s=-3), False),
    "Pa": (1, _d(m=-1, kg=1, s=-2), True), "bar": (1e5, _d(m=-1, kg=1, s=-2), True),
    "atm": (101325, _d(m=-1, kg=1, s=-2), False),
    "psi": (6894.757293168, _d(m=-1, kg=1, s=-2), False),
    "mmHg": (133.322387415, _d(m=-1, kg=1, s=-2), False),
    "torr": (133.322368421, _d(m=-1, kg=1, s=-2), False),
    "inHg": (3386.389, _d(m=-1, kg=1, s=-2), False),
    "Hz": (1, _d(s=-1), True), "C": (1, _d(s=1, a=1), True),
    "V": (1, _d(m=2, kg=1, s=-3, a=-1), True), "ohm": (1, _d(m=2, kg=1, s=-3, a=-2), True),
    "F": (1, _d(m=-2, kg=-1, s=4, a=2), True), "T": (1, _d(kg=1, s=-2, a=-1), True),
    "Wb": (1, _d(m=2, kg=1, s=-2, a=-1), True), "H": (1, _d(m=2, kg=1, s=-2, a=-2), True),
    "rad": (1, _d(), False), "deg": (math.pi / 180, _d(), False),
    "rpm": (2 * math.pi / 60, _d(s=-1), False), "mph": (0.44704, _d(m=1, s=-1), False),
    "knot": (1852 / 3600, _d(m=1, s=-1), False), "kn": (1852 / 3600, _d(m=1, s=-1), False),
    "M": (1000, _d(m=-3, mol=1), False), "percent": (0.01, _d(), False),
    "ppm": (1e-6, _d(), False),
}
_ALIASES = {"Ω": "ohm", "µ": "u", "μ": "u", "°": "deg", "hour": "h", "hours": "h",
            "sec": "s", "second": "s", "seconds": "s", "minute": "min", "minutes": "min",
            "litre": "L", "liter": "L", "meter": "m", "metre": "m", "gram": "g",
            "pound": "lb", "lbs": "lb", "inch": "in", "foot": "ft", "feet": "ft",
            "mile": "mi", "year": "yr", "years": "yr", "days": "day", "Btu": "BTU",
            "btu": "BTU", "kwh": "kWh", "knots": "kn", "%": "percent"}
_TEMPS = {"degC": ("C", 1.0, 273.15), "°C": ("C", 1.0, 273.15), "celsius": ("C", 1.0, 273.15),
          "degF": ("F", 5 / 9, 459.67), "°F": ("F", 5 / 9, 459.67),
          "fahrenheit": ("F", 5 / 9, 459.67), "K": ("K", 1.0, 0.0), "kelvin": ("K", 1.0, 0.0),
          "degR": ("R", 5 / 9, 0.0), "°R": ("R", 5 / 9, 0.0), "rankine": ("R", 5 / 9, 0.0)}
_TEMP_INTERVAL = {"degC": 1.0, "°C": 1.0, "degF": 5 / 9, "°F": 5 / 9, "degR": 5 / 9,
                  "°R": 5 / 9}
_PREFIX = {"Y": 1e24, "Z": 1e21, "E": 1e18, "P": 1e15, "T": 1e12, "G": 1e9, "M": 1e6,
           "k": 1e3, "h": 1e2, "da": 1e1, "d": 1e-1, "c": 1e-2, "m": 1e-3, "u": 1e-6,
           "µ": 1e-6, "μ": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "a": 1e-18}
_DIM_NAMES: dict[Dims, str] = {
    _d(): "dimensionless", _d(m=1): "length", _d(kg=1): "mass", _d(s=1): "time",
    _d(k=1): "temperature", _d(m=2): "area", _d(m=3): "volume",
    _d(m=1, s=-1): "speed", _d(m=1, s=-2): "acceleration", _d(m=1, kg=1, s=-2): "force",
    _d(m=2, kg=1, s=-2): "energy", _d(m=2, kg=1, s=-3): "power",
    _d(m=-1, kg=1, s=-2): "pressure", _d(s=-1): "frequency", _d(kg=1, m=-3): "density",
    _d(m=3, s=-1): "volume flow", _d(kg=1, s=-1): "mass flow",
    _d(m=2, s=-2, k=-1): "specific heat", _d(m=1, kg=1, s=-3, k=-1): "thermal conductivity",
    _d(kg=1, s=-3, k=-1): "heat transfer coefficient (U-value)",
    _d(m=-3, mol=1): "concentration", _d(m=2, kg=1, s=-3, a=-1): "voltage",
    _d(s=1, a=1): "charge", _d(a=1): "current", _d(m=-1, kg=1, s=-1): "dynamic viscosity",
    _d(m=2, s=-1): "kinematic viscosity", _d(m=2, kg=1, s=-1): "angular momentum",
}


def _lookup(name: str) -> tuple[float, Dims]:
    name = _ALIASES.get(name, name)
    if name in _TEMP_INTERVAL:
        return _TEMP_INTERVAL[name], _d(k=1)
    if name in ("kelvin",):
        return 1.0, _d(k=1)
    if name in UNITS:
        f, dims, _ = UNITS[name]
        return f, dims
    for p in sorted(_PREFIX, key=len, reverse=True):
        if name.startswith(p) and len(name) > len(p):
            base = _ALIASES.get(name[len(p):], name[len(p):])
            if base in UNITS and UNITS[base][2]:
                f, dims, _ = UNITS[base]
                return _PREFIX[p] * f, dims
    raise ToolError(f"Unknown unit '{name}'.", code="invalid_arguments")


def parse_unit(expr: str) -> tuple[float, Dims]:
    text = (expr.replace("²", "^2").replace("³", "^3").replace("·", "*").replace("\u00d7", "*")
            .replace("⁻¹", "^-1").strip())
    text = re.sub(r"(?<=[A-Za-zΩ])\s+(?=[A-Za-zΩ(])", "*", text)
    text = re.sub(r"(?<=[A-Za-zΩ])(-?\d+)", r"^\1", text)
    toks: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        m = re.compile(r"\s*(\d+(?:\.\d+)?|[A-Za-z°µμΩ%]+|[*/^()]|-\d+)").match(text, pos)
        if not m or not m.group(1):
            raise ToolError(f"Cannot read unit '{expr}'.", code="invalid_arguments")
        tok = m.group(1)
        kind = ("num" if re.fullmatch(r"-?\d+(?:\.\d+)?", tok) else
                "op" if tok in "*/^()" else "name")
        toks.append((kind, tok))
        pos = m.end()
    i = 0

    def peek() -> tuple[str, str] | None:
        return toks[i] if i < len(toks) else None

    def factor() -> tuple[float, list[int]]:
        nonlocal i
        t = peek()
        if t is None:
            raise ToolError(f"Incomplete unit '{expr}'.", code="invalid_arguments")
        if t == ("op", "("):
            i += 1
            f, d = expr_()
            if peek() != ("op", ")"):
                raise ToolError(f"Unbalanced brackets in '{expr}'.", code="invalid_arguments")
            i += 1
        elif t[0] == "name":
            i += 1
            f0, d0 = _lookup(t[1])
            f, d = f0, list(d0)
        elif t[0] == "num" and t[1] == "1":
            i += 1
            f, d = 1.0, [0] * 7
        else:
            raise ToolError(f"Unexpected '{t[1]}' in unit '{expr}'.", code="invalid_arguments")
        if peek() == ("op", "^"):
            i += 1
            e = peek()
            if e is None or e[0] != "num" or "." in e[1]:
                raise ToolError(f"Exponents must be integers in '{expr}'.",
                                code="invalid_arguments")
            i += 1
            n = int(e[1])
            if abs(n) > 6:
                raise ToolError("Exponent too large.", code="invalid_arguments")
            f, d = f ** n, [x * n for x in d]
        return f, d

    def expr_() -> tuple[float, list[int]]:
        nonlocal i
        f, d = factor()
        while (t := peek()) is not None and t in (("op", "*"), ("op", "/")):
            i += 1
            f2, d2 = factor()
            if t[1] == "*":
                f, d = f * f2, [a + b for a, b in zip(d, d2, strict=True)]
            else:
                f, d = f / f2, [a - b for a, b in zip(d, d2, strict=True)]
        return f, d

    f, d = expr_()
    if i != len(toks):
        raise ToolError(f"Cannot read unit '{expr}'.", code="invalid_arguments")
    return f, (d[0], d[1], d[2], d[3], d[4], d[5], d[6])


def _dims_str(d: Dims) -> str:
    parts = [f"{n}^{e}" if e != 1 else n for n, e in zip(_BASE_NAMES, d, strict=True) if e]
    return "*".join(parts) or "1"


class Conversion(ToolInput):
    value: float = Field(ge=-1e30, le=1e30, description="Number to convert.")
    from_unit: str = Field(min_length=1, max_length=60, description="Unit of the value, "
                           "e.g. 'kWh', 'psi', 'degF', 'km/h', 'BTU/h', 'J/(kg*K)'.")
    to_unit: str = Field(min_length=1, max_length=60, description="Target unit.")


class UnitInput(ToolInput):
    conversions: list[Conversion] = Field(min_length=1, max_length=30,
                                          description="Conversions to perform.")


class ConversionResult(ToolOutput):
    value: float
    from_unit: str
    to_unit: str
    result: float | None
    quantity: str | None
    si_value: float | None
    si_unit: str | None
    error: str | None


class UnitOutput(ToolOutput):
    results: list[ConversionResult]
    insights: list[str]


def convert(c: Conversion) -> ConversionResult:
    try:
        fu, tu = c.from_unit.strip(), c.to_unit.strip()
        if fu in _TEMPS and tu in _TEMPS and _TEMPS[fu][0] != _TEMPS[tu][0]:
            _, f1, o1 = _TEMPS[fu]
            _, f2, o2 = _TEMPS[tu]
            kelvin = (c.value + o1) * f1
            if kelvin < -1e-9:
                raise ToolError("That is below absolute zero.", code="invalid_arguments")
            res = kelvin / f2 - o2
            return ConversionResult(value=c.value, from_unit=fu, to_unit=tu, result=_sig(res, 10),
                                    quantity="temperature", si_value=_sig(kelvin, 10),
                                    si_unit="K", error=None)
        f1, d1 = parse_unit(fu)
        f2, d2 = parse_unit(tu)
        if d1 != d2:
            raise ToolError(f"Cannot convert {_DIM_NAMES.get(d1, _dims_str(d1))} "
                            f"({fu}) to {_DIM_NAMES.get(d2, _dims_str(d2))} ({tu}).",
                            code="incompatible_units")
        si = c.value * f1
        return ConversionResult(value=c.value, from_unit=fu, to_unit=tu,
                                result=_sig(si / f2, 10), quantity=_DIM_NAMES.get(d1),
                                si_value=_sig(si, 10), si_unit=_dims_str(d1), error=None)
    except ToolError as exc:
        return ConversionResult(value=c.value, from_unit=c.from_unit, to_unit=c.to_unit,
                                result=None, quantity=None, si_value=None, si_unit=None,
                                error=str(exc))


class UnitConverterTool(Tool[UnitInput, UnitOutput]):
    name = "unit_converter"
    description = ("Convert engineering and scientific units with dimensional analysis: SI "
                   "prefixes, imperial and US units, compound units (kW*h, BTU/h, J/(kg*K), "
                   "W/(m^2*K), lb/ft^3, km/h), energy, pressure, power, viscosity and "
                   "temperatures (degC, degF, K). Refuses incompatible dimensions instead of "
                   "guessing.")
    input_model = UnitInput
    output_model = UnitOutput
    category = "physics"

    async def run(self, args: UnitInput, ctx: ToolContext) -> UnitOutput:
        res = [convert(c) for c in args.conversions]
        ins = [f"{r.value:g} {r.from_unit} = {r.result:.6g} {r.to_unit}" for r in res
               if r.result is not None][:10]
        bad = [r for r in res if r.error]
        if bad:
            ins.append(f"{len(bad)} conversion(s) failed: {bad[0].error}")
        if any("degC" in r.from_unit or "degF" in r.from_unit for r in res
               if "/" in r.from_unit or "*" in r.from_unit):
            ins.append("Temperatures inside compound units are treated as intervals "
                       "(1 degC = 1 K), which is right for J/(kg*degC).")
        return UnitOutput(results=res, insights=ins)


# ============================================================== measurement uncertainty
_NP_FUNCS: dict[str, Any] = {"sqrt": np.sqrt, "log": np.log, "ln": np.log,
                             "log10": np.log10, "exp": np.exp, "sin": np.sin, "cos": np.cos,
                             "tan": np.tan, "asin": np.arcsin, "acos": np.arccos,
                             "atan": np.arctan, "abs": np.abs}
_NP_CONSTS = {"pi": math.pi, "e": math.e}


def compile_expression(expr: str, names: set[str]) -> ast.Expression:
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ToolError("The formula is not valid arithmetic.", code="invalid_arguments") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id not in names and node.id not in _NP_FUNCS and node.id not in _NP_CONSTS:
                raise ToolError(f"'{node.id}' in the formula is not a declared variable.",
                                code="invalid_arguments")
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _NP_FUNCS \
                    or node.keywords or len(node.args) != 1:
                raise ToolError("Only " + ", ".join(sorted(_NP_FUNCS)) + " with one argument "
                                "are allowed.", code="invalid_arguments")
        elif not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
                                   ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
                                   ast.USub, ast.UAdd)):
            raise ToolError("Only numbers, variables, + - * / ** and math functions are "
                            "allowed.", code="invalid_arguments")
        if isinstance(node, ast.Constant) and type(node.value) not in (int, float):
            raise ToolError("Only numeric constants are allowed.", code="invalid_arguments")
    return tree


def evaluate(tree: ast.Expression, env: dict[str, Any]) -> Any:
    def ev(n: ast.AST) -> Any:
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            assert isinstance(n.value, int | float)
            return float(n.value)
        if isinstance(n, ast.Name):
            return env[n.id] if n.id in env else _NP_CONSTS[n.id]
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
            if np.any(np.abs(b) > 50):
                raise ToolError("Exponent too large.", code="out_of_range")
            return np.power(a, b)
        assert isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        return _NP_FUNCS[n.func.id](ev(n.args[0]))

    with np.errstate(all="ignore"):
        return ev(tree)


class UncVariable(ToolInput):
    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,30}$", description="Variable name "
                      "used in the formula.")
    value: float = Field(ge=-1e15, le=1e15, description="Best estimate.")
    uncertainty: float = Field(ge=0, le=1e15, description="Uncertainty, interpreted by "
                                                          "`kind`.")
    kind: Literal["standard", "expanded_k2", "half_width"] = Field(
        default="standard", description="'standard' (1 sigma), 'expanded_k2' (a k=2 "
                                        "certificate value) or 'half_width' (tolerance "
                                        "+/- a, e.g. resolution or spec).")
    distribution: Literal["normal", "rectangular", "triangular"] = Field(
        default="normal", description="Distribution for half-width and Monte Carlo.")
    degrees_of_freedom: float | None = Field(default=None, gt=0, le=1e6,
                                             description="Degrees of freedom (n-1 for a "
                                                         "Type A estimate); omit for "
                                                         "infinite.")
    unit: str = Field(default="", max_length=20, description="Unit label, optional.")


class UncertaintyInput(ToolInput):
    formula: str = Field(min_length=1, max_length=300, description="Measurement model, e.g. "
                         "'m / (pi * (d/2)**2 * h)' for density.")
    variables: list[UncVariable] = Field(min_length=1, max_length=20,
                                         description="Input quantities.")
    coverage_k: float | None = Field(default=None, gt=0, le=5, description="Coverage factor; "
                                     "default from effective degrees of freedom (2 when "
                                     "infinite, ~95%).")
    monte_carlo_trials: int = Field(default=50000, ge=0, le=200000, description="Monte Carlo "
                                    "draws for the GUM-S1 check; 0 skips it.")
    seed: int = Field(default=7, ge=0, le=2**31, description="Random seed.")
    result_unit: str = Field(default="", max_length=20, description="Unit of the result.")

    @model_validator(mode="after")
    def _names(self) -> UncertaintyInput:
        names = [v.name for v in self.variables]
        if len(set(names)) != len(names):
            raise ValueError("variable names must be unique")
        clash = set(names) & (set(_NP_FUNCS) | set(_NP_CONSTS))
        if clash:
            raise ValueError(f"'{sorted(clash)[0]}' is reserved; rename the variable")
        return self


class BudgetRow(ToolOutput):
    name: str
    value: float
    standard_uncertainty: float
    sensitivity: float
    contribution: float
    variance_share_pct: float


class UncertaintyOutput(ToolOutput):
    value: float
    combined_standard_uncertainty: float
    effective_dof: float | None
    coverage_k: float
    expanded_uncertainty: float
    relative_expanded_pct: float | None
    result: str
    budget: list[BudgetRow]
    monte_carlo_mean: float | None
    monte_carlo_std: float | None
    monte_carlo_interval_95: list[float]
    gum_vs_monte_carlo_agree: bool | None
    insights: list[str]


def _std_u(v: UncVariable) -> float:
    if v.kind == "standard":
        return v.uncertainty
    if v.kind == "expanded_k2":
        return v.uncertainty / 2
    return v.uncertainty / (math.sqrt(6) if v.distribution == "triangular" else
                            math.sqrt(3) if v.distribution == "rectangular" else 1.0)


def _t95(dof: float) -> float:
    if dof >= 1e5:
        return 1.959964
    # Cornish-Fisher style expansion of the t quantile; accurate to ~1e-3 for dof >= 2
    z = 1.959964
    g1 = (z ** 3 + z) / 4
    g2 = (5 * z ** 5 + 16 * z ** 3 + 3 * z) / 96
    g3 = (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / 384
    return z + g1 / dof + g2 / dof ** 2 + g3 / dof ** 3


def uncertainty(a: UncertaintyInput) -> UncertaintyOutput:
    names = {v.name for v in a.variables}
    tree = compile_expression(a.formula, names)
    base = {v.name: v.value for v in a.variables}
    y = float(evaluate(tree, base))
    if not math.isfinite(y):
        raise ToolError("The formula is undefined at these values (division by zero or a "
                        "log of a negative number?).", code="invalid_arguments")
    rows: list[BudgetRow] = []
    contribs: list[tuple[UncVariable, float, float]] = []
    for v in a.variables:
        u = _std_u(v)
        h = max(abs(v.value) * 1e-6, u * 1e-3, 1e-12)
        up = float(evaluate(tree, {**base, v.name: v.value + h}))
        dn = float(evaluate(tree, {**base, v.name: v.value - h}))
        c = (up - dn) / (2 * h) if math.isfinite(up) and math.isfinite(dn) else 0.0
        contribs.append((v, u, c))
    uc2 = sum((c * u) ** 2 for _, u, c in contribs)
    uc = math.sqrt(uc2)
    for v, u, c in contribs:
        rows.append(BudgetRow(name=v.name, value=v.value, standard_uncertainty=_sig(u),
                              sensitivity=_sig(c), contribution=_sig(abs(c * u)),
                              variance_share_pct=_r((c * u) ** 2 / uc2 * 100, 2) if uc2 else 0))
    rows.sort(key=lambda r: -r.variance_share_pct)
    finite = [(v, u, c) for v, u, c in contribs if v.degrees_of_freedom and c * u]
    dof = None
    if finite and uc > 0:
        den = sum((c * u) ** 4 / (v.degrees_of_freedom or 1) for v, u, c in finite)
        dof = uc ** 4 / den if den else None
    k = a.coverage_k or (_t95(dof) if dof else 2.0)
    big_u = k * uc
    mc_mean = mc_std = None
    interval: list[float] = []
    agree = None
    if a.monte_carlo_trials:
        rng = np.random.default_rng(a.seed)
        n = a.monte_carlo_trials
        env: dict[str, Any] = {}
        for v in a.variables:
            u = _std_u(v)
            if v.distribution == "rectangular":
                hw = u * math.sqrt(3)
                env[v.name] = rng.uniform(v.value - hw, v.value + hw, n)
            elif v.distribution == "triangular":
                hw = u * math.sqrt(6)
                env[v.name] = rng.triangular(v.value - hw, v.value, v.value + hw, n)
            else:
                env[v.name] = rng.normal(v.value, u, n) if u > 0 else np.full(n, v.value)
        sims = np.asarray(evaluate(tree, env), dtype=float)
        sims = sims[np.isfinite(sims)]
        if sims.size > n * 0.9:
            mc_mean, mc_std = float(sims.mean()), float(sims.std(ddof=1))
            lo, hi = np.percentile(sims, [2.5, 97.5])
            interval = [_sig(float(lo)), _sig(float(hi))]
            agree = abs(mc_std - uc) <= 0.1 * uc if uc > 0 else mc_std < 1e-12
    unit = f" {a.result_unit}" if a.result_unit else ""
    digits = 2
    if big_u > 0:
        mag = math.floor(math.log10(big_u))
        decimals = max(0, -(mag - (digits - 1)))
        result = f"{y:.{decimals}f} +/- {big_u:.{decimals}f}{unit} (k = {k:.2f})"
    else:
        result = f"{y:g}{unit} (no uncertainty)"
    ins = [f"Result {result}; combined standard uncertainty {uc:.3g}."]
    if rows and rows[0].variance_share_pct >= 50:
        ins.append(f"{rows[0].name} dominates ({rows[0].variance_share_pct:.0f}% of the "
                   "variance): improve that measurement first.")
    small = [r.name for r in rows if r.variance_share_pct < 1]
    if small:
        ins.append("Negligible contributors (<1%): " + ", ".join(small[:6]) + ".")
    if dof is not None:
        ins.append(f"Effective degrees of freedom {dof:.1f} (Welch-Satterthwaite), so "
                   f"k = {k:.2f} for ~95% coverage.")
    if agree is False:
        ins.append("Monte Carlo and the linear (GUM) estimate disagree by more than 10%: "
                   "the model is non-linear here; report the Monte Carlo interval "
                   f"[{interval[0]:g}, {interval[1]:g}].")
    elif agree:
        ins.append("Monte Carlo confirms the linear propagation (within 10%).")
    return UncertaintyOutput(value=_sig(y, 10), combined_standard_uncertainty=_sig(uc),
                             effective_dof=_r(dof, 1) if dof is not None else None,
                             coverage_k=_r(k, 3), expanded_uncertainty=_sig(big_u),
                             relative_expanded_pct=_r(abs(big_u / y) * 100, 4) if y else None,
                             result=result, budget=rows,
                             monte_carlo_mean=_sig(mc_mean) if mc_mean is not None else None,
                             monte_carlo_std=_sig(mc_std) if mc_std is not None else None,
                             monte_carlo_interval_95=interval, gum_vs_monte_carlo_agree=agree,
                             insights=ins)


class MeasurementUncertaintyTool(Tool[UncertaintyInput, UncertaintyOutput]):
    name = "measurement_uncertainty"
    description = ("Build a GUM measurement-uncertainty budget for any formula: standard "
                   "uncertainties from certificates, tolerances or repeat readings, numeric "
                   "sensitivity coefficients, each input's share of the variance, combined "
                   "and expanded uncertainty with Welch-Satterthwaite coverage, and a Monte "
                   "Carlo (GUM Supplement 1) cross-check. For labs, calibration and QA.")
    input_model = UncertaintyInput
    output_model = UncertaintyOutput
    category = "physics"
    timeout_s = 15.0

    async def run(self, args: UncertaintyInput, ctx: ToolContext) -> UncertaintyOutput:
        return uncertainty(args)


# ==================================================================== solar PV designer
class SolarInput(ToolInput):
    peak_sun_hours: float = Field(gt=0.5, le=9, description="Average daily solar "
                                  "irradiation on the panels, kWh/m2/day (peak sun hours), "
                                  "from a solar map such as Global Solar Atlas.")
    system_kw: float | None = Field(default=None, gt=0, le=100000, description="System size "
                                    "kWp; omit to size from consumption.")
    annual_consumption_kwh: float | None = Field(default=None, gt=0, le=1e10,
                                                 description="Annual electricity use, kWh.")
    target_offset_pct: float = Field(default=100, gt=0, le=200, description="Share of "
                                     "consumption to generate when sizing, %.")
    panel_watts: float = Field(default=450, ge=100, le=1000, description="Panel rating, W.")
    panel_area_m2: float = Field(default=2.1, gt=0.5, le=5, description="Panel area, m2.")
    temp_coefficient_pct_per_c: float = Field(default=-0.35, ge=-1, le=0,
                                              description="Power temperature coefficient, "
                                                          "%/C.")
    avg_ambient_temp_c: float = Field(default=20, ge=-30, le=50, description="Average "
                                      "daytime ambient temperature, C.")
    inverter_efficiency_pct: float = Field(default=96.5, ge=80, le=100,
                                           description="Inverter efficiency, %.")
    system_losses_pct: float = Field(default=8, ge=0, le=40, description="Soiling, wiring, "
                                     "mismatch and downtime losses, %.")
    shading_pct: float = Field(default=0, ge=0, le=80, description="Shading loss, %.")
    degradation_pct_per_year: float = Field(default=0.5, ge=0, le=3,
                                            description="Annual output degradation, %.")
    lifetime_years: int = Field(default=25, ge=5, le=40, description="Analysis life, years.")
    cost_per_watt: float = Field(default=1.0, gt=0, le=20, description="Installed cost per "
                                 "Wp.")
    incentive_pct: float = Field(default=0, ge=0, le=90, description="Subsidy or tax credit, "
                                 "% of cost.")
    om_cost_per_kw_year: float = Field(default=15, ge=0, le=500, description="O&M per kWp "
                                       "per year.")
    electricity_price: float = Field(default=0.15, gt=0, le=5, description="Price paid for "
                                     "grid electricity per kWh.")
    export_price: float = Field(default=0.05, ge=0, le=5, description="Price received for "
                                "exported kWh.")
    self_consumption_pct: float = Field(default=70, ge=0, le=100, description="Share of "
                                        "generation used on site, %.")
    price_escalation_pct: float = Field(default=3, ge=-5, le=20, description="Annual "
                                        "electricity price increase, %.")
    discount_rate_pct: float = Field(default=7, ge=0, le=30, description="Discount rate, %.")
    grid_emission_factor: float = Field(default=0.4, ge=0, le=1.5, description="Grid CO2, "
                                        "kg per kWh.")

    @model_validator(mode="after")
    def _size(self) -> SolarInput:
        if self.system_kw is None and self.annual_consumption_kwh is None:
            raise ValueError("give system_kw or annual_consumption_kwh")
        return self


class SolarYear(ToolOutput):
    year: int
    production_kwh: float
    savings: float
    cumulative_cash: float


class SolarOutput(ToolOutput):
    system_kw: float
    panels: int
    panel_area_m2: float
    roof_area_needed_m2: float
    performance_ratio_pct: float
    specific_yield_kwh_per_kwp: float
    first_year_kwh: float
    lifetime_kwh: float
    consumption_offset_pct: float | None
    capex: float
    first_year_savings: float
    simple_payback_years: float | None
    npv: float
    irr_pct: float | None
    lcoe: float
    co2_avoided_tonnes: float
    years: list[SolarYear]
    insights: list[str]


def design_solar(a: SolarInput) -> SolarOutput:
    cell = a.avg_ambient_temp_c + 22
    temp_loss = max(0.0, -a.temp_coefficient_pct_per_c / 100 * (cell - 25))
    pr = ((1 - temp_loss) * a.inverter_efficiency_pct / 100 * (1 - a.system_losses_pct / 100)
          * (1 - a.shading_pct / 100))
    spec = a.peak_sun_hours * 365 * pr
    kw = a.system_kw or ((a.annual_consumption_kwh or 0) * a.target_offset_pct / 100 / spec)
    panels = max(1, math.ceil(kw * 1000 / a.panel_watts - 1e-9))
    kw = panels * a.panel_watts / 1000
    y1 = kw * spec
    capex = kw * 1000 * a.cost_per_watt * (1 - a.incentive_pct / 100)
    rate = a.discount_rate_pct / 100
    flows = [-capex]
    years: list[SolarYear] = []
    pv_cost = capex
    pv_kwh = 0.0
    total_kwh = 0.0
    cum = -capex
    for t in range(1, a.lifetime_years + 1):
        prod = y1 * (1 - a.degradation_pct_per_year / 100) ** (t - 1)
        esc = (1 + a.price_escalation_pct / 100) ** (t - 1)
        value = prod * (a.self_consumption_pct / 100 * a.electricity_price
                        + (1 - a.self_consumption_pct / 100) * a.export_price) * esc
        om = a.om_cost_per_kw_year * kw
        inverter = kw * 1000 * 0.1 if t == 12 and a.lifetime_years > 12 else 0.0
        cf = value - om - inverter
        flows.append(cf)
        cum += cf
        pv_cost += (om + inverter) / (1 + rate) ** t
        pv_kwh += prod / (1 + rate) ** t
        total_kwh += prod
        years.append(SolarYear(year=t, production_kwh=_r(prod, 0), savings=_r(cf, 0),
                               cumulative_cash=_r(cum, 0)))
    npv = sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))
    irr = _irr(flows)
    pb = _payback(flows)
    lcoe = pv_cost / pv_kwh
    offset = y1 / a.annual_consumption_kwh * 100 if a.annual_consumption_kwh else None
    co2 = total_kwh * a.grid_emission_factor / 1000
    ins = [f"{kw:.2f} kWp ({panels} x {a.panel_watts:g} W panels) makes about {y1:,.0f} kWh "
           f"in year one ({spec:.0f} kWh/kWp, performance ratio {pr * 100:.0f}%)."]
    if pb is not None:
        ins.append(f"Pays back in {pb:.1f} years; NPV {npv:,.0f} at {a.discount_rate_pct:g}%"
                   + (f", IRR {irr * 100:.1f}%." if irr is not None else "."))
    else:
        ins.append("Does not pay back within the analysis life at these prices.")
    ins.append(f"Levelised cost {lcoe:.3f} per kWh vs {a.electricity_price:g} grid price"
               + (": cheaper than the grid." if lcoe < a.electricity_price else "."))
    if a.self_consumption_pct < 50 and a.export_price < a.electricity_price / 2:
        ins.append("Low self-consumption with a poor export price: shift loads to midday or "
                   "add a battery (battery_storage_sizer).")
    if temp_loss > 0.08:
        ins.append(f"Heat costs {temp_loss * 100:.0f}% of output: ventilated mounting or "
                   "low-coefficient panels help in hot climates.")
    ins.append(f"Avoids about {co2:,.0f} t CO2 over {a.lifetime_years} years. Includes an "
               "inverter replacement in year 12. A site survey confirms shading and roof "
               "capacity.")
    return SolarOutput(system_kw=_r(kw, 2), panels=panels,
                       panel_area_m2=_r(panels * a.panel_area_m2, 1),
                       roof_area_needed_m2=_r(panels * a.panel_area_m2 * 1.25, 1),
                       performance_ratio_pct=_r(pr * 100, 1),
                       specific_yield_kwh_per_kwp=_r(spec, 0), first_year_kwh=_r(y1, 0),
                       lifetime_kwh=_r(total_kwh, 0),
                       consumption_offset_pct=_r(offset, 1) if offset is not None else None,
                       capex=_r(capex, 0), first_year_savings=_r(flows[1], 0),
                       simple_payback_years=_r(pb, 1) if pb is not None else None,
                       npv=_r(npv, 0), irr_pct=_r(irr * 100, 2) if irr is not None else None,
                       lcoe=_r(lcoe, 4), co2_avoided_tonnes=_r(co2, 1), years=years,
                       insights=ins)


class SolarPvDesignerTool(Tool[SolarInput, SolarOutput]):
    name = "solar_pv_designer"
    description = ("Design a rooftop or ground solar PV system: size from consumption or kWp, "
                   "panel count and roof area, performance ratio with temperature and system "
                   "losses, yearly production with degradation, savings with "
                   "self-consumption and export, payback, NPV, IRR, LCOE and CO2 avoided.")
    input_model = SolarInput
    output_model = SolarOutput
    category = "physics"

    async def run(self, args: SolarInput, ctx: ToolContext) -> SolarOutput:
        return design_solar(args)


# ================================================================ battery storage sizer
class BatteryInput(ToolInput):
    hourly_load_kw: list[float] = Field(min_length=24, max_length=24,
                                        description="Typical day's average load per hour "
                                                    "(24 values, kW), midnight first.")
    hourly_solar_kw: list[float] | None = Field(default=None, min_length=24, max_length=24,
                                                description="Solar output per hour, kW "
                                                            "(24 values), optional.")
    hourly_price: list[float] | None = Field(default=None, min_length=24, max_length=24,
                                             description="Import price per kWh by hour (24 "
                                                         "values); else peak / off-peak.")
    peak_price: float = Field(default=0.30, ge=0, le=10, description="Peak price per kWh.")
    offpeak_price: float = Field(default=0.12, ge=0, le=10, description="Off-peak price per "
                                 "kWh.")
    peak_hours: list[int] = Field(default_factory=lambda: [17, 18, 19, 20],
                                  max_length=24, description="Hours (0-23) charged at the "
                                                             "peak price.")
    export_price: float = Field(default=0.04, ge=0, le=10, description="Price received for "
                                "exported solar, per kWh.")
    demand_charge_per_kw_month: float = Field(default=0, ge=0, le=1000,
                                              description="Demand charge per kW of monthly "
                                                          "peak, optional.")
    battery_cost_per_kwh: float = Field(default=400, gt=0, le=5000, description="Installed "
                                        "cost per kWh of capacity.")
    round_trip_efficiency_pct: float = Field(default=90, ge=50, le=100,
                                             description="Round-trip efficiency, %.")
    c_rate: float = Field(default=0.5, gt=0, le=4, description="Max power as a fraction of "
                          "capacity per hour.")
    depth_of_discharge_pct: float = Field(default=90, ge=20, le=100,
                                          description="Usable share of capacity, %.")
    cycle_life: int = Field(default=6000, ge=500, le=50000, description="Rated full cycles.")
    calendar_life_years: int = Field(default=15, ge=3, le=30, description="Calendar life.")
    discount_rate_pct: float = Field(default=7, ge=0, le=30, description="Discount rate, %.")
    candidate_sizes_kwh: list[float] | None = Field(default=None, min_length=1, max_length=12,
                                                    description="Capacities to compare, "
                                                                "kWh; auto if omitted.")

    @field_validator("hourly_load_kw", "hourly_solar_kw", "hourly_price")
    @classmethod
    def _nonneg(cls, v: list[float] | None) -> list[float] | None:
        if v is not None and any(x < 0 or x > 1e6 for x in v):
            raise ValueError("hourly values must be between 0 and 1e6")
        return v

    @field_validator("peak_hours")
    @classmethod
    def _ph(cls, v: list[int]) -> list[int]:
        if any(not 0 <= h <= 23 for h in v):
            raise ValueError("peak hours must be 0-23")
        return v


class BatteryOption(ToolOutput):
    capacity_kwh: float
    power_kw: float
    daily_savings: float
    annual_savings: float
    peak_reduction_kw: float
    cycles_per_year: float
    life_years: float
    capex: float
    npv: float
    payback_years: float | None


class HourPlan(ToolOutput):
    hour: int
    load_kw: float
    solar_kw: float
    price: float
    charge_kw: float
    discharge_kw: float
    grid_kw: float


class BatteryOutput(ToolOutput):
    options: list[BatteryOption]
    recommended_kwh: float | None
    schedule: list[HourPlan]
    baseline_daily_cost: float
    insights: list[str]


def _dispatch(a: BatteryInput, cap: float, price: list[float]) -> tuple[float, float,
                                                                        list[HourPlan], float]:
    """One repeating day: peak shaving first (if demand is charged), then price arbitrage."""
    load = a.hourly_load_kw
    solar = a.hourly_solar_kw or [0.0] * 24
    eff = a.round_trip_efficiency_pct / 100
    usable = cap * a.depth_of_discharge_pct / 100
    pmax = cap * a.c_rate
    deficit = [max(0.0, ld - s) for ld, s in zip(load, solar, strict=True)]
    surplus = [max(0.0, s - ld) for ld, s in zip(load, solar, strict=True)]
    dis = [0.0] * 24
    chg_solar = [0.0] * 24
    chg_grid = [0.0] * 24
    old_peak = max(deficit)
    grid_cap = math.inf

    def charge_room(k: int, cap_kw: float) -> tuple[float, float]:
        """(solar, grid) energy hour k can still absorb with imports capped at cap_kw."""
        room = pmax - chg_solar[k] - chg_grid[k]
        sol = max(0.0, min(room, surplus[k] - chg_solar[k]))
        grd = max(0.0, min(room - sol, cap_kw - deficit[k] - chg_grid[k]))
        return sol, grd

    def source(need: float, exclude: set[int], cap_kw: float,
               max_cost: float = math.inf) -> float:
        """Charge up to `need` kWh from the cheapest hours; return the energy found."""
        offers: list[tuple[float, int, str]] = []
        for k in range(24):
            if k in exclude or dis[k] > 0:
                continue
            sol, grd = charge_room(k, cap_kw)
            if sol > 1e-12:
                offers.append((a.export_price, k, "solar"))
            if grd > 1e-12:
                offers.append((price[k], k, "grid"))
        offers.sort()
        got = 0.0
        for cost, k, kind in offers:
            if got >= need - 1e-12 or cost >= max_cost:
                break
            sol, grd = charge_room(k, cap_kw)
            take = min(need - got, sol if kind == "solar" else grd)
            if take <= 1e-12:
                continue
            if kind == "solar":
                chg_solar[k] += take
            else:
                chg_grid[k] += take
            got += take
        return got

    if a.demand_charge_per_kw_month and old_peak > 0:
        def feasible(t: float) -> bool:
            over = [max(0.0, d - t) for d in deficit]
            if max(over) > pmax + 1e-9 or sum(over) > usable + 1e-9:
                return False
            supply = 0.0
            for k in range(24):
                if over[k] > 0:
                    continue
                supply += min(pmax, max(0.0, surplus[k]) + max(0.0, t - deficit[k]))
            return supply * eff >= sum(over) - 1e-9

        lo, hi = 0.0, old_peak
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if feasible(mid) else (mid, hi)
        target = hi
        if target < old_peak - 1e-6:
            shave = {h for h in range(24) if deficit[h] > target}
            for h in shave:
                dis[h] = deficit[h] - target
            source(sum(dis) / eff, shave, target)
            grid_cap = target
    # arbitrage with the energy left
    remaining = usable - sum(dis)
    order = sorted((h for h in range(24) if deficit[h] - dis[h] > 1e-9),
                   key=lambda h: (-price[h], -deficit[h]))
    for h in order:
        if remaining <= 1e-9:
            break
        if chg_grid[h] > 0 or chg_solar[h] > 0:
            continue
        want = min(pmax - dis[h], deficit[h] - dis[h], remaining)
        if want <= 1e-9:
            continue
        got = source(want / eff, {h}, grid_cap, max_cost=price[h] * eff)
        dis[h] += got * eff
        remaining -= got * eff
    sched: list[HourPlan] = []
    savings = 0.0
    grid = []
    for h in range(24):
        g = deficit[h] - dis[h] + chg_grid[h]
        grid.append(g)
        savings += dis[h] * price[h] - chg_grid[h] * price[h] - chg_solar[h] * a.export_price
        sched.append(HourPlan(hour=h, load_kw=_r(load[h], 2), solar_kw=_r(solar[h], 2),
                              price=price[h], charge_kw=_r(chg_solar[h] + chg_grid[h], 2),
                              discharge_kw=_r(dis[h], 2), grid_kw=_r(g, 2)))
    peak_red = max(0.0, old_peak - max(grid))
    return savings, peak_red, sched, sum(dis)


def size_battery(a: BatteryInput) -> BatteryOutput:
    price = a.hourly_price or [a.peak_price if h in a.peak_hours else a.offpeak_price
                               for h in range(24)]
    solar = a.hourly_solar_kw or [0.0] * 24
    deficit = [max(0.0, ld - s) for ld, s in zip(a.hourly_load_kw, solar, strict=True)]
    baseline = sum(d * p for d, p in zip(deficit, price, strict=True)) - sum(
        max(0.0, s - ld) * a.export_price for ld, s in zip(a.hourly_load_kw, solar, strict=True))
    if a.candidate_sizes_kwh:
        sizes = sorted(set(a.candidate_sizes_kwh))
    else:
        daily = sum(deficit) or sum(a.hourly_load_kw)
        sizes = sorted({float(f"{daily * f:.2g}") for f in (0.1, 0.2, 0.3, 0.45, 0.6, 0.8, 1.0)
                        if daily * f > 0})
    if any(s <= 0 for s in sizes):
        raise ToolError("Battery sizes must be positive.", code="invalid_arguments")
    rate = a.discount_rate_pct / 100
    opts: list[BatteryOption] = []
    scheds: dict[float, list[HourPlan]] = {}
    for cap in sizes:
        daily_s, peak_red, sched, throughput = _dispatch(a, cap, price)
        usable = cap * a.depth_of_discharge_pct / 100
        cycles = throughput / usable * 365 if usable else 0
        life = min(float(a.calendar_life_years), a.cycle_life / cycles if cycles else 99.0)
        annual = daily_s * 365 + peak_red * a.demand_charge_per_kw_month * 12
        capex = cap * a.battery_cost_per_kwh
        flows = [-capex] + [annual * 0.98 ** (t - 1) for t in range(1, math.floor(life) + 1)]
        frac = life - math.floor(life)
        if frac > 0:
            flows.append(annual * 0.98 ** math.floor(life) * frac)
        npv = sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))
        opts.append(BatteryOption(capacity_kwh=cap, power_kw=_r(cap * a.c_rate, 2),
                                  daily_savings=_r(daily_s, 2), annual_savings=_r(annual, 0),
                                  peak_reduction_kw=_r(peak_red, 2),
                                  cycles_per_year=_r(cycles, 0), life_years=_r(life, 1),
                                  capex=_r(capex, 0), npv=_r(npv, 0),
                                  payback_years=_r(capex / annual, 1) if annual > 0 else None))
        scheds[cap] = sched
    best = max(opts, key=lambda o: o.npv)
    rec = best.capacity_kwh if best.npv > 0 else None
    show = scheds[rec if rec is not None else best.capacity_kwh]
    ins = [f"Baseline grid cost about {baseline:,.2f} per day."]
    if rec is not None:
        ins.append(f"Best size {rec:g} kWh / {best.power_kw:g} kW: saves {best.annual_savings:,.0f}"
                   f" a year, NPV {best.npv:,.0f}, payback {best.payback_years} years.")
        if best.peak_reduction_kw > 0:
            ins.append(f"Cuts the grid peak by {best.peak_reduction_kw:g} kW.")
    else:
        ins.append(f"No size pays back at {a.battery_cost_per_kwh:g} per kWh: the price "
                   "spread is too small. Revisit with a time-of-use tariff, demand charges or "
                   "cheaper batteries.")
    spread = max(price) - min(price)
    ins.append(f"Price spread {spread:.3f} per kWh; arbitrage needs spread x efficiency to "
               "beat battery wear.")
    ins.append("Dispatch assumes one daily cycle, a repeating typical day and perfect "
               "foresight; real savings are usually 10-20% lower.")
    return BatteryOutput(options=opts, recommended_kwh=rec, schedule=show,
                         baseline_daily_cost=_r(baseline, 2), insights=ins)


class BatteryStorageSizerTool(Tool[BatteryInput, BatteryOutput]):
    name = "battery_storage_sizer"
    description = ("Size a behind-the-meter battery for a home, shop, factory or EV depot: "
                   "simulates a typical day's dispatch (solar self-consumption, time-of-use "
                   "arbitrage, peak shaving for demand charges) for several capacities, then "
                   "compares savings, cycles, life, NPV and payback, with an hourly charge / "
                   "discharge schedule.")
    input_model = BatteryInput
    output_model = BatteryOutput
    category = "physics"

    async def run(self, args: BatteryInput, ctx: ToolContext) -> BatteryOutput:
        return size_battery(args)


# ================================================================ building energy audit
_FUEL = {"gas_boiler": (0.9, 0.183), "oil_boiler": (0.85, 0.247),
         "electric_resistance": (1.0, None), "heat_pump": (3.0, None)}


class Element(ToolInput):
    name: str = Field(min_length=1, max_length=60, description="Element, e.g. 'walls', "
                                                               "'roof', 'windows'.")
    area_m2: float = Field(gt=0, le=1e6, description="Area, m2.")
    u_value: float = Field(gt=0, le=10, description="U-value, W/(m2 K). Typical: solid wall "
                                                    "2.0, insulated wall 0.3, single glazing "
                                                    "5.0, double 2.8, triple 0.8.")


class Upgrade(ToolInput):
    name: str = Field(min_length=1, max_length=80, description="Measure name.")
    element: str = Field(min_length=1, max_length=60, description="Element name it changes, "
                         "or 'air_tightness'.")
    new_value: float = Field(gt=0, le=10, description="New U-value, or new air changes per "
                                                      "hour for air_tightness.")
    cost: float = Field(ge=0, le=1e9, description="Installed cost.")


class BuildingInput(ToolInput):
    elements: list[Element] = Field(min_length=1, max_length=40,
                                    description="Envelope elements losing heat to outside.")
    heating_degree_days: float = Field(ge=0, le=10000, description="Annual heating degree "
                                       "days (K day) for the site, e.g. from degreedays.net.")
    volume_m3: float = Field(default=0, ge=0, le=1e7, description="Heated air volume, m3.")
    air_changes_per_hour: float = Field(default=0.7, ge=0, le=10, description="Infiltration "
                                        "and ventilation air changes per hour.")
    cooling_degree_days: float = Field(default=0, ge=0, le=6000, description="Annual cooling "
                                       "degree days, optional.")
    design_temp_difference_k: float = Field(default=25, gt=0, le=60, description="Inside "
                                            "minus coldest outside design temperature, K.")
    heating_system: Literal["gas_boiler", "oil_boiler", "electric_resistance", "heat_pump"] = \
        Field(default="gas_boiler", description="Current heating system.")
    efficiency_or_cop: float | None = Field(default=None, gt=0.3, le=7,
                                            description="Seasonal efficiency (boilers) or "
                                                        "COP (heat pumps); typical default.")
    fuel_price_per_kwh: float = Field(default=0.08, ge=0, le=5, description="Price per kWh "
                                      "of gas or oil.")
    electricity_price: float = Field(default=0.25, ge=0, le=5, description="Electricity price "
                                     "per kWh.")
    cooling_cop: float = Field(default=3.0, gt=0.5, le=10, description="Cooling seasonal COP.")
    grid_emission_factor: float = Field(default=0.4, ge=0, le=1.5, description="Electricity "
                                        "CO2, kg per kWh.")
    heat_pump_cop: float = Field(default=3.0, gt=1, le=7, description="COP to assume for a "
                                 "heat-pump switch comparison.")
    upgrades: list[Upgrade] = Field(default_factory=list, max_length=20,
                                    description="Measures to evaluate.")


class LossRow(ToolOutput):
    name: str
    heat_loss_w_per_k: float
    share_pct: float


class UpgradeResult(ToolOutput):
    name: str
    annual_saving: float
    energy_saved_kwh: float
    co2_saved_kg: float
    cost: float
    payback_years: float | None


class BuildingOutput(ToolOutput):
    heat_loss_coefficient_w_per_k: float
    breakdown: list[LossRow]
    design_heat_load_kw: float
    annual_heat_demand_kwh: float
    annual_heating_energy_kwh: float
    annual_heating_cost: float
    annual_cooling_cost: float
    annual_co2_kg: float
    upgrades: list[UpgradeResult]
    heat_pump_switch: dict[str, float] | None
    insights: list[str]


def _heating(a: BuildingInput, h: float) -> tuple[float, float, float, float]:
    demand = h * a.heating_degree_days * 24 / 1000
    eff, ef = _FUEL[a.heating_system]
    eff = a.efficiency_or_cop or eff
    energy = demand / eff
    if a.heating_system in ("gas_boiler", "oil_boiler"):
        cost = energy * a.fuel_price_per_kwh
        co2 = energy * (ef or 0)
    else:
        cost = energy * a.electricity_price
        co2 = energy * a.grid_emission_factor
    return demand, energy, cost, co2


def audit_building(a: BuildingInput) -> BuildingOutput:
    names = {e.name for e in a.elements}

    def coeff(elements: list[Element], ach: float) -> tuple[float, list[tuple[str, float]]]:
        rows = [(e.name, e.area_m2 * e.u_value) for e in elements]
        rows.append(("ventilation / air leakage", 0.33 * ach * a.volume_m3))
        return sum(v for _, v in rows), rows

    h, rows = coeff(a.elements, a.air_changes_per_hour)
    if h <= 0:
        raise ToolError("No heat loss: add elements or volume.", code="invalid_arguments")
    demand, energy, cost, co2 = _heating(a, h)
    cool_kwh = h * a.cooling_degree_days * 24 / 1000 / a.cooling_cop
    cool_cost = cool_kwh * a.electricity_price
    co2 += cool_kwh * a.grid_emission_factor
    ups: list[UpgradeResult] = []
    for u in a.upgrades:
        if u.element != "air_tightness" and u.element not in names:
            raise ToolError(f"Upgrade '{u.name}' targets unknown element '{u.element}'.",
                            code="invalid_arguments")
        els = [Element(name=e.name, area_m2=e.area_m2, u_value=u.new_value)
               if e.name == u.element else e for e in a.elements]
        ach = u.new_value if u.element == "air_tightness" else a.air_changes_per_hour
        h2, _ = coeff(els, ach)
        _d2, e2, c2, co2_2 = _heating(a, h2)
        cool2 = h2 * a.cooling_degree_days * 24 / 1000 / a.cooling_cop
        saving = (cost - c2) + (cool_kwh - cool2) * a.electricity_price
        ups.append(UpgradeResult(name=u.name, annual_saving=_r(saving, 0),
                                 energy_saved_kwh=_r(energy - e2 + cool_kwh - cool2, 0),
                                 co2_saved_kg=_r(co2 - co2_2 - cool2 * a.grid_emission_factor,
                                                 0),
                                 cost=u.cost,
                                 payback_years=_r(u.cost / saving, 1) if saving > 0 else None))
    ups.sort(key=lambda x: (x.payback_years is None, x.payback_years or 0))
    hp = None
    if a.heating_system != "heat_pump":
        hp_energy = demand / a.heat_pump_cop
        hp_cost = hp_energy * a.electricity_price
        hp_co2 = hp_energy * a.grid_emission_factor
        hp = {"annual_electricity_kwh": _r(hp_energy, 0), "annual_cost": _r(hp_cost, 0),
              "annual_saving": _r(cost - hp_cost, 0),
              "co2_saving_kg": _r(_heating(a, h)[3] - hp_co2, 0)}
    breakdown = [LossRow(name=n, heat_loss_w_per_k=_r(v, 1), share_pct=_r(v / h * 100, 1))
                 for n, v in sorted(rows, key=lambda r: -r[1])]
    ins = [f"Heat loss {h:,.0f} W/K: design load {h * a.design_temp_difference_k / 1000:.1f} "
           f"kW, about {demand:,.0f} kWh of heat a year costing {cost:,.0f}."]
    top = breakdown[0]
    ins.append(f"Biggest loss: {top.name} ({top.share_pct:.0f}%).")
    if ups:
        best = ups[0]
        if best.payback_years is not None:
            ins.append(f"Quickest payback: {best.name}, {best.payback_years:g} years "
                       f"({best.annual_saving:,.0f} a year).")
    if hp:
        verdict = "saves" if hp["annual_saving"] > 0 else "costs"
        ins.append(f"A heat pump (COP {a.heat_pump_cop:g}) {verdict} "
                   f"{abs(hp['annual_saving']):,.0f} a year and changes CO2 by "
                   f"{-hp['co2_saving_kg']:,.0f} kg.")
    ins.append("Steady-state degree-day method: ignores solar and internal gains, so it "
               "overstates heating and understates cooling. Good for ranking measures; an "
               "energy assessor confirms before investing.")
    return BuildingOutput(heat_loss_coefficient_w_per_k=_r(h, 1), breakdown=breakdown,
                          design_heat_load_kw=_r(h * a.design_temp_difference_k / 1000, 2),
                          annual_heat_demand_kwh=_r(demand, 0),
                          annual_heating_energy_kwh=_r(energy, 0),
                          annual_heating_cost=_r(cost, 0), annual_cooling_cost=_r(cool_cost, 0),
                          annual_co2_kg=_r(co2, 0), upgrades=ups, heat_pump_switch=hp, insights=ins)


class BuildingEnergyAuditTool(Tool[BuildingInput, BuildingOutput]):
    name = "building_energy_audit"
    description = ("Energy audit of a building or facility: fabric (U-value x area) and "
                   "ventilation heat loss, design heating load, degree-day annual heating "
                   "and cooling energy, cost and CO2, a payback-ranked list of upgrades "
                   "(insulation, glazing, air tightness) and a heat-pump switch comparison.")
    input_model = BuildingInput
    output_model = BuildingOutput
    category = "physics"

    async def run(self, args: BuildingInput, ctx: ToolContext) -> BuildingOutput:
        return audit_building(args)


# ================================================================= pipe flow calculator
ROUGHNESS_MM = {"commercial_steel": 0.045, "stainless_steel": 0.015, "pvc": 0.0015,
                "copper": 0.0015, "hdpe": 0.007, "cast_iron": 0.26, "galvanized": 0.15,
                "concrete": 0.3}
FLUIDS = {"water_20c": (998.2, 1.002e-3), "water_60c": (983.2, 4.67e-4),
          "seawater": (1025.0, 1.08e-3), "glycol_30pct": (1040.0, 2.5e-3),
          "diesel": (832.0, 2.5e-3), "hydraulic_oil": (870.0, 0.04),
          "air_20c": (1.204, 1.81e-5)}
FITTINGS_K = {"elbow_90": 0.75, "elbow_45": 0.35, "tee_through": 0.4, "tee_branch": 1.0,
              "gate_valve": 0.17, "ball_valve": 0.05, "butterfly_valve": 0.5,
              "globe_valve": 6.0, "check_valve": 2.0, "entrance": 0.5, "exit": 1.0}


def friction_factor(re_n: float, rel_rough: float) -> float:
    if re_n < 2300:
        return 64 / re_n
    f = 0.25 / math.log10(rel_rough / 3.7 + 5.74 / re_n ** 0.9) ** 2  # Swamee-Jain start
    for _ in range(50):
        new = (-2 * math.log10(rel_rough / 3.7 + 2.51 / (re_n * math.sqrt(f)))) ** -2
        if abs(new - f) < 1e-12:
            break
        f = new
    if re_n < 4000:  # transitional: interpolate laminar and turbulent
        w = (re_n - 2300) / 1700
        f = (1 - w) * 64 / 2300 + w * f
    return f


class PipeInput(ToolInput):
    flow_rate_m3_h: float = Field(gt=0, le=1e6, description="Volume flow, m3/h.")
    inner_diameter_mm: float = Field(gt=1, le=5000, description="Pipe inside diameter, mm.")
    length_m: float = Field(gt=0, le=1e6, description="Pipe length, m.")
    material: Literal["commercial_steel", "stainless_steel", "pvc", "copper", "hdpe",
                      "cast_iron", "galvanized", "concrete"] = Field(
        default="commercial_steel", description="Pipe material (sets roughness).")
    fluid: Literal["water_20c", "water_60c", "seawater", "glycol_30pct", "diesel",
                   "hydraulic_oil", "air_20c", "custom"] = Field(
        default="water_20c", description="Fluid; 'custom' uses density and viscosity.")
    density_kg_m3: float | None = Field(default=None, gt=0, le=25000,
                                        description="custom fluid density, kg/m3.")
    viscosity_pa_s: float | None = Field(default=None, gt=0, le=100,
                                         description="custom fluid dynamic viscosity, Pa s.")
    fittings: dict[str, int] = Field(default_factory=dict, description="Fitting counts, e.g. "
                                     "{'elbow_90': 6, 'gate_valve': 2, 'check_valve': 1}. "
                                     "Types: " + ", ".join(FITTINGS_K) + ".")
    elevation_gain_m: float = Field(default=0, ge=-2000, le=2000, description="Outlet height "
                                    "above inlet, m.")
    pump_efficiency_pct: float = Field(default=70, ge=10, le=95, description="Pump "
                                       "efficiency, %.")
    motor_efficiency_pct: float = Field(default=92, ge=50, le=99, description="Motor "
                                        "efficiency, %.")
    operating_hours_per_year: float = Field(default=4000, ge=0, le=8784,
                                            description="Running hours per year.")
    electricity_price: float = Field(default=0.15, ge=0, le=5, description="Price per kWh.")

    @model_validator(mode="after")
    def _f(self) -> PipeInput:
        if self.fluid == "custom" and (self.density_kg_m3 is None or
                                       self.viscosity_pa_s is None):
            raise ValueError("custom fluid needs density_kg_m3 and viscosity_pa_s")
        bad = [k for k in self.fittings if k not in FITTINGS_K]
        if bad:
            raise ValueError(f"unknown fitting '{bad[0]}'")
        if any(n < 0 or n > 1000 for n in self.fittings.values()):
            raise ValueError("fitting counts must be 0-1000")
        return self


class PipeOption(ToolOutput):
    inner_diameter_mm: float
    velocity_m_s: float
    total_head_m: float
    electrical_kw: float
    annual_energy_cost: float


class PipeOutput(ToolOutput):
    velocity_m_s: float
    reynolds_number: float
    regime: Literal["laminar", "transitional", "turbulent"]
    friction_factor: float
    friction_head_m: float
    fittings_head_m: float
    total_head_m: float
    pressure_drop_kpa: float
    hydraulic_kw: float
    electrical_kw: float
    annual_energy_kwh: float
    annual_energy_cost: float
    size_options: list[PipeOption]
    insights: list[str]


def _pipe(a: PipeInput, d_mm: float) -> dict[str, float]:
    rho, mu = (FLUIDS[a.fluid] if a.fluid != "custom"
               else (a.density_kg_m3 or 1000.0, a.viscosity_pa_s or 1e-3))
    q = a.flow_rate_m3_h / 3600
    d = d_mm / 1000
    v = q / (math.pi * d * d / 4)
    re_n = rho * v * d / mu
    f = friction_factor(re_n, ROUGHNESS_MM[a.material] / d_mm)
    vh = v * v / (2 * G)
    hf = f * a.length_m / d * vh
    k = sum(FITTINGS_K[n] * c for n, c in a.fittings.items())
    hk = k * vh
    head = hf + hk + a.elevation_gain_m
    hyd = rho * G * q * max(0.0, head) / 1000
    elec = hyd / (a.pump_efficiency_pct / 100 * a.motor_efficiency_pct / 100)
    return {"v": v, "re": re_n, "f": f, "hf": hf, "hk": hk, "head": head, "rho": rho,
            "hyd": hyd, "elec": elec, "kwh": elec * a.operating_hours_per_year,
            "cost": elec * a.operating_hours_per_year * a.electricity_price}


def pipe_flow(a: PipeInput) -> PipeOutput:
    r = _pipe(a, a.inner_diameter_mm)
    regime: Literal["laminar", "transitional", "turbulent"] = (
        "laminar" if r["re"] < 2300 else "transitional" if r["re"] < 4000 else "turbulent")
    opts = []
    for m in (0.75, 1.0, 1.25, 1.5, 2.0):
        d = a.inner_diameter_mm * m
        o = _pipe(a, d)
        opts.append(PipeOption(inner_diameter_mm=_r(d, 1), velocity_m_s=_r(o["v"], 2),
                               total_head_m=_r(o["head"], 2), electrical_kw=_r(o["elec"], 3),
                               annual_energy_cost=_r(o["cost"], 0)))
    liquid = a.fluid not in ("air_20c",) and (a.fluid != "custom" or (a.density_kg_m3 or 0)
                                               > 100)
    ins = [f"{a.flow_rate_m3_h:g} m3/h through {a.inner_diameter_mm:g} mm: velocity "
           f"{r['v']:.2f} m/s, Re {r['re']:,.0f} ({regime}), friction factor {r['f']:.4f}."]
    ins.append(f"Head {r['head']:.1f} m (pipe {r['hf']:.1f}, fittings {r['hk']:.1f}, "
               f"elevation {a.elevation_gain_m:g}); pump draws {r['elec']:.2f} kW, about "
               f"{r['cost']:,.0f} a year.")
    if liquid and r["v"] > 3:
        bigger = next((o for o in opts if o.velocity_m_s <= 2.5), None)
        ins.append("Velocity above ~3 m/s causes noise, erosion and water hammer"
                   + (f"; {bigger.inner_diameter_mm:g} mm would cut energy cost to "
                      f"{bigger.annual_energy_cost:,.0f} a year." if bigger else "."))
    elif liquid and r["v"] < 0.5:
        ins.append("Velocity under 0.5 m/s: solids may settle; a smaller pipe is cheaper to "
                   "install.")
    if r["hk"] > r["hf"]:
        ins.append("Fittings lose more than the pipe itself: fewer elbows or low-loss valves "
                   "pay off.")
    ins.append("Typical fitting K values and fluid properties at the stated temperature; "
               "check the pump curve for the duty point.")
    return PipeOutput(velocity_m_s=_r(r["v"], 3), reynolds_number=_r(r["re"], 0),
                      regime=regime, friction_factor=_r(r["f"], 5),
                      friction_head_m=_r(r["hf"], 3), fittings_head_m=_r(r["hk"], 3),
                      total_head_m=_r(r["head"], 3),
                      pressure_drop_kpa=_r(r["rho"] * G * (r["hf"] + r["hk"]) / 1000, 3),
                      hydraulic_kw=_r(r["hyd"], 3), electrical_kw=_r(r["elec"], 3),
                      annual_energy_kwh=_r(r["kwh"], 0), annual_energy_cost=_r(r["cost"], 0),
                      size_options=opts, insights=ins)


class PipeFlowCalculatorTool(Tool[PipeInput, PipeOutput]):
    name = "pipe_flow_calculator"
    description = ("Pipe and pump sizing for water, glycol, oil, air or custom fluids: "
                   "velocity, Reynolds number, Colebrook friction factor, pipe and fitting "
                   "losses, pressure drop, pump power and annual energy cost, compared "
                   "across pipe sizes to find the cheapest to run.")
    input_model = PipeInput
    output_model = PipeOutput
    category = "physics"

    async def run(self, args: PipeInput, ctx: ToolContext) -> PipeOutput:
        return pipe_flow(args)


# ====================================================================== beam calculator
# E (GPa), design strength (MPa), density (kg/m3)
MATERIALS = {"steel_s275": (210, 275, 7850), "steel_s355": (210, 355, 7850),
             "aluminium_6061_t6": (69, 240, 2700), "timber_c24": (11, 24, 420),
             "glulam_gl24h": (11.5, 24, 420)}


class BeamLoad(ToolInput):
    type: Literal["point", "udl"] = Field(description="'point' (kN) or 'udl' (uniformly "
                                                      "distributed, kN/m).")
    magnitude: float = Field(ge=-1e5, le=1e5, description="kN for point loads, kN/m for "
                                                          "UDLs; positive acts downward.")
    position_m: float | None = Field(default=None, ge=0, le=1000,
                                     description="point: distance from the left support "
                                                 "(or fixed end), m.")
    start_m: float | None = Field(default=None, ge=0, le=1000, description="udl: start, m "
                                  "(default 0).")
    end_m: float | None = Field(default=None, ge=0, le=1000, description="udl: end, m "
                                "(default span).")


class BeamSection(ToolInput):
    shape: Literal["rectangle", "circle", "rect_hollow", "circular_tube", "custom"] = Field(
        description="Cross-section shape.")
    width_mm: float | None = Field(default=None, gt=0, le=5000, description="rectangle / "
                                   "rect_hollow width, mm.")
    height_mm: float | None = Field(default=None, gt=0, le=5000, description="rectangle / "
                                    "rect_hollow depth, mm.")
    diameter_mm: float | None = Field(default=None, gt=0, le=5000, description="circle / "
                                      "circular_tube outside diameter, mm.")
    thickness_mm: float | None = Field(default=None, gt=0, le=500, description="Wall "
                                       "thickness for hollow sections, mm.")
    i_cm4: float | None = Field(default=None, gt=0, le=1e9, description="custom: second "
                                "moment of area, cm4 (from a section table).")
    w_cm3: float | None = Field(default=None, gt=0, le=1e8, description="custom: elastic "
                                "section modulus, cm3.")
    area_cm2: float | None = Field(default=None, gt=0, le=1e6, description="custom: area, "
                                   "cm2 (for self-weight).")


class BeamInput(ToolInput):
    support: Literal["simply_supported", "cantilever", "fixed_fixed"] = Field(
        description="Support condition. Cantilever is fixed at x = 0.")
    span_m: float = Field(gt=0, le=200, description="Span, m.")
    loads: list[BeamLoad] = Field(min_length=1, max_length=30, description="Loads.")
    section: BeamSection = Field(description="Cross-section.")
    material: Literal["steel_s275", "steel_s355", "aluminium_6061_t6", "timber_c24",
                      "glulam_gl24h", "custom"] = Field(default="steel_s275",
                                                        description="Material.")
    e_gpa: float | None = Field(default=None, gt=0, le=1500, description="custom: Young's "
                                "modulus, GPa.")
    strength_mpa: float | None = Field(default=None, gt=0, le=5000, description="custom: "
                                       "bending strength (yield), MPa.")
    density_kg_m3: float | None = Field(default=None, gt=0, le=25000, description="custom: "
                                        "density, kg/m3.")
    include_self_weight: bool = Field(default=True, description="Add the beam's own weight.")
    safety_factor: float = Field(default=1.5, ge=1, le=5, description="Factor on strength.")
    deflection_limit_ratio: float | None = Field(default=None, ge=50, le=2000,
                                                 description="Allowed deflection as span / "
                                                             "N; default 360, cantilever "
                                                             "180.")

    @model_validator(mode="after")
    def _check(self) -> BeamInput:
        s = self.section
        need = {"rectangle": ["width_mm", "height_mm"], "circle": ["diameter_mm"],
                "rect_hollow": ["width_mm", "height_mm", "thickness_mm"],
                "circular_tube": ["diameter_mm", "thickness_mm"],
                "custom": ["i_cm4", "w_cm3"]}[s.shape]
        missing = [f for f in need if getattr(s, f) is None]
        if missing:
            raise ValueError(f"{s.shape} section needs " + ", ".join(missing))
        if s.shape == "rect_hollow" and 2 * (s.thickness_mm or 0) >= min(s.width_mm or 0,
                                                                          s.height_mm or 0):
            raise ValueError("wall thickness too large for the section")
        if s.shape == "circular_tube" and 2 * (s.thickness_mm or 0) >= (s.diameter_mm or 0):
            raise ValueError("wall thickness too large for the tube")
        if self.material == "custom" and (self.e_gpa is None or self.strength_mpa is None):
            raise ValueError("custom material needs e_gpa and strength_mpa")
        for ld in self.loads:
            if ld.type == "point":
                if ld.position_m is None:
                    raise ValueError("point loads need position_m")
                if ld.position_m > self.span_m:
                    raise ValueError("point load is beyond the span")
            else:
                st, en = ld.start_m or 0, ld.end_m if ld.end_m is not None else self.span_m
                if not 0 <= st < en <= self.span_m:
                    raise ValueError("udl start/end must lie within the span, start < end")
        return self


class BeamPoint(ToolOutput):
    x_m: float
    shear_kn: float
    moment_knm: float
    deflection_mm: float


class BeamOutput(ToolOutput):
    reactions: dict[str, float]
    max_moment_knm: float
    max_moment_at_m: float
    max_shear_kn: float
    max_deflection_mm: float
    max_deflection_at_m: float
    bending_stress_mpa: float
    allowable_stress_mpa: float
    stress_utilisation_pct: float
    deflection_ratio: float | None
    deflection_limit_mm: float
    deflection_utilisation_pct: float
    passes: bool
    self_weight_kn_m: float
    section_properties: dict[str, float]
    required_w_cm3: float
    required_i_cm4: float
    diagram: list[BeamPoint]
    insights: list[str]


def _section(s: BeamSection) -> tuple[float, float, float, float]:
    """I (m4), W (m3), area (m2), extreme fibre distance (m)."""
    if s.shape == "rectangle":
        b, h = (s.width_mm or 0) / 1000, (s.height_mm or 0) / 1000
        i_ = b * h ** 3 / 12
        return i_, i_ / (h / 2), b * h, h / 2
    if s.shape == "rect_hollow":
        b, h, t = (s.width_mm or 0) / 1000, (s.height_mm or 0) / 1000, (s.thickness_mm or 0) / 1000
        i_ = (b * h ** 3 - (b - 2 * t) * (h - 2 * t) ** 3) / 12
        return i_, i_ / (h / 2), b * h - (b - 2 * t) * (h - 2 * t), h / 2
    if s.shape == "circle":
        d = (s.diameter_mm or 0) / 1000
        i_ = math.pi * d ** 4 / 64
        return i_, i_ / (d / 2), math.pi * d * d / 4, d / 2
    if s.shape == "circular_tube":
        d, t = (s.diameter_mm or 0) / 1000, (s.thickness_mm or 0) / 1000
        di = d - 2 * t
        i_ = math.pi * (d ** 4 - di ** 4) / 64
        return i_, i_ / (d / 2), math.pi * (d * d - di * di) / 4, d / 2
    i_ = (s.i_cm4 or 0) * 1e-8
    w = (s.w_cm3 or 0) * 1e-6
    return i_, w, (s.area_cm2 or 0) * 1e-4, i_ / w


def analyse_beam(a: BeamInput) -> BeamOutput:
    span = a.span_m
    e_gpa, fy, rho = (MATERIALS[a.material] if a.material != "custom"
                      else (a.e_gpa or 200, a.strength_mpa or 250, a.density_kg_m3 or 0))
    i_, w_mod, area, _c = _section(a.section)
    sw = rho * area * G / 1000 if a.include_self_weight else 0.0  # kN/m
    loads: list[tuple[str, float, float, float]] = []  # kind, mag, a, b
    for ld in a.loads:
        if ld.type == "point":
            loads.append(("p", ld.magnitude, ld.position_m or 0, ld.position_m or 0))
        else:
            loads.append(("u", ld.magnitude, ld.start_m or 0,
                          ld.end_m if ld.end_m is not None else span))
    if sw:
        loads.append(("u", sw, 0.0, span))
    n = 2001
    x = np.linspace(0, span, n)
    total_w = 0.0
    moment_about_0 = 0.0
    for kind, mag, s0, s1 in loads:
        f = mag if kind == "p" else mag * (s1 - s0)
        xc = s0 if kind == "p" else (s0 + s1) / 2
        total_w += f
        moment_about_0 += f * xc
    m = np.zeros(n)
    v = np.zeros(n)
    reactions: dict[str, float] = {}
    if a.support == "cantilever":
        # free body to the right of x
        for kind, mag, s0, s1 in loads:
            if kind == "p":
                right = x < s0
                v += np.where(right, mag, 0.0)
                m -= np.where(right, mag * (s0 - x), 0.0)
            else:
                lo = np.maximum(x, s0)
                length = np.clip(s1 - lo, 0, None)
                v += mag * length
                m -= mag * length * ((lo + s1) / 2 - x) * (length > 0)
        reactions = {"fixed_end_force_kn": _r(total_w, 3),
                     "fixed_end_moment_knm": _r(-moment_about_0, 3)}
    else:
        r2 = moment_about_0 / span
        r1 = total_w - r2
        v += r1
        m += r1 * x
        for kind, mag, s0, s1 in loads:
            if kind == "p":
                left = x > s0
                v -= np.where(left, mag, 0.0)
                m -= np.where(left, mag * (x - s0), 0.0)
            else:
                hi = np.minimum(x, s1)
                length = np.clip(hi - s0, 0, None)
                v -= mag * length
                m -= mag * length * (x - (s0 + hi) / 2) * (length > 0)
        reactions = {"left_kn": _r(r1, 3), "right_kn": _r(r2, 3)}
        if a.support == "fixed_fixed":
            int_m = np.trapezoid(m, x)
            int_xm = np.trapezoid(x * m, x)
            mat = np.array([[span / 2, span / 2], [span ** 2 / 6, span ** 2 / 3]])
            ma, mb = np.linalg.solve(mat, -np.array([int_m, int_xm]))
            m = m + ma * (1 - x / span) + mb * x / span
            v = v + (mb - ma) / span
            reactions = {"left_kn": _r(r1 + (mb - ma) / span, 3),
                         "right_kn": _r(r2 - (mb - ma) / span, 3),
                         "left_moment_knm": _r(float(ma), 3),
                         "right_moment_knm": _r(float(mb), 3)}
    ei = e_gpa * 1e9 * i_  # N m2
    kappa = m * 1e3 / ei
    slope = np.concatenate([[0.0], np.cumsum((kappa[1:] + kappa[:-1]) / 2 * np.diff(x))])
    defl = np.concatenate([[0.0], np.cumsum((slope[1:] + slope[:-1]) / 2 * np.diff(x))])
    if a.support != "cantilever":
        defl = defl - defl[-1] * x / span  # enforce y(L) = 0 with y(0) = 0
    defl_mm = -defl * 1000  # downward positive
    im = int(np.argmax(np.abs(m)))
    idf = int(np.argmax(np.abs(defl_mm)))
    mmax = float(m[im])
    dmax = float(defl_mm[idf])
    stress = abs(mmax) * 1e3 / w_mod / 1e6
    allow = fy / a.safety_factor
    ratio_n = a.deflection_limit_ratio or (180 if a.support == "cantilever" else 360)
    dlim = span * 1000 / ratio_n
    util_s = stress / allow * 100
    util_d = abs(dmax) / dlim * 100
    passes = util_s <= 100 and util_d <= 100
    req_w = abs(mmax) * 1e3 / (allow * 1e6) * 1e6
    req_i = i_ * 1e8 * abs(dmax) / dlim if dmax else 0.0
    step = (n - 1) // 40
    diag = [BeamPoint(x_m=_r(float(x[k]), 3), shear_kn=_r(float(v[k]), 3),
                      moment_knm=_r(float(m[k]), 3), deflection_mm=_r(float(defl_mm[k]), 3))
            for k in range(0, n, step)]
    ins = [f"Max moment {abs(mmax):.2f} kNm at {x[im]:.2f} m; bending stress {stress:.1f} MPa "
           f"vs {allow:.0f} MPa allowed ({util_s:.0f}%)."]
    ins.append(f"Max deflection {abs(dmax):.1f} mm at {x[idf]:.2f} m vs limit {dlim:.1f} mm "
               f"(span/{ratio_n:g}, {util_d:.0f}%).")
    if not passes:
        governs = "strength" if util_s > util_d else "deflection"
        ins.append(f"Fails on {governs}: need W >= {req_w:,.0f} cm3 and I >= {req_i:,.0f} "
                   "cm4, a deeper section, or a shorter span.")
    elif max(util_s, util_d) < 40:
        ins.append("Under 40% utilised: a lighter section would save material and cost.")
    if sw:
        ins.append(f"Self-weight {sw:.3f} kN/m included.")
    ins.append("Elastic, unfactored check without lateral-torsional buckling, shear, "
               "bearing or vibration: a structural engineer must verify before building.")
    return BeamOutput(reactions=reactions, max_moment_knm=_r(abs(mmax), 3),
                      max_moment_at_m=_r(float(x[im]), 3),
                      max_shear_kn=_r(float(np.max(np.abs(v))), 3),
                      max_deflection_mm=_r(abs(dmax), 3), max_deflection_at_m=_r(float(x[idf]), 3),
                      bending_stress_mpa=_r(stress, 2), allowable_stress_mpa=_r(allow, 2),
                      stress_utilisation_pct=_r(util_s, 1),
                      deflection_ratio=_r(span * 1000 / abs(dmax), 0) if dmax else None,
                      deflection_limit_mm=_r(dlim, 2), deflection_utilisation_pct=_r(util_d, 1),
                      passes=passes, self_weight_kn_m=_r(sw, 4),
                      section_properties={"i_cm4": _r(i_ * 1e8, 2), "w_cm3": _r(w_mod * 1e6, 2),
                                          "area_cm2": _r(area * 1e4, 2),
                                          "e_gpa": e_gpa, "strength_mpa": fy},
                      required_w_cm3=_r(req_w, 1), required_i_cm4=_r(req_i, 1), diagram=diag,
                      insights=ins)


class BeamCalculatorTool(Tool[BeamInput, BeamOutput]):
    name = "beam_calculator"
    description = ("Check a beam, shelf, lintel or bracket: simply supported, cantilever or "
                   "fixed-fixed with point loads and full or partial UDLs plus self-weight; "
                   "reactions, shear and moment diagrams, deflection, bending stress "
                   "utilisation for steel, aluminium, timber or custom materials and "
                   "sections, and the section needed if it fails.")
    input_model = BeamInput
    output_model = BeamOutput
    category = "physics"

    async def run(self, args: BeamInput, ctx: ToolContext) -> BeamOutput:
        return analyse_beam(args)
