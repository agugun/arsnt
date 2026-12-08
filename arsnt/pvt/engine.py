"""NeqSim-based PVT engine: EOS characterisation, lab-experiment simulation, tuning and
black-oil table generation for OPM (METRIC units: bar, degC, sm3/sm3, rm3/sm3, cP, kg/m3).

Black-oil method (depletion + separator, Whitson-Torp style):
  * deplete the reservoir fluid at reservoir temperature from Psat down the pressure grid,
    removing the equilibrium gas at each step (as in a DL experiment);
  * flash each step's equilibrium oil through the separator train to stock tank:
    Rs = separator gas (sm3) / stock-tank oil (sm3), Bo = reservoir oil volume / stock-tank oil volume;
  * compress each saturated oil to higher grid pressures for the undersaturated PVTO rows;
  * PVDG from each step's equilibrium gas (dry-gas assumption: liquid dropped from that gas is ignored);
  * PVTW from the McCain correlations at the given salinity.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from neqsim import jneqsim

P_SC = 1.01325          # bar
T_SC = 15.56            # degC (60 F)
EOS_CLASSES = {"PR": "SystemPrEos", "PR78": "SystemPrEos1978", "SRK": "SystemSrkEos"}

_ts = jneqsim.thermo.system
_Ops = jneqsim.thermodynamicoperations.ThermodynamicOperations


@dataclass
class FluidSpec:
    """Everything needed to rebuild a characterised fluid deterministically."""
    composition: dict[str, float]            # NeqSim component name -> mol %
    tbp_fractions: list[dict] = field(default_factory=list)  # single carbon numbers ahead of the plus fraction:
    #                                        {name: "C7", mol: mol %, mw: kg/mol, density: g/cm3 (specific gravity)}
    plus_name: str = "C7"
    plus_mol: float = 0.0                    # mol %
    plus_mw: float = 0.200                   # kg/mol
    plus_density: float = 0.85               # g/cm3 (specific gravity)
    temperature_c: float = 100.0
    eos: str = "PR"
    volume_shift: bool = True
    pseudo_components: int = 6
    kij_c1_plus: float | None = None         # methane / plus-fraction pseudo-components BIP (None = NeqSim default)
    lbc_parameters: list[float] | None = None  # oil and gas viscosity by LBC with these five dense-fluid coefficients,
    #                                        regressed to the lab viscosity (None = NeqSim's default model, PFCT)
    # regressed to the lab DL (Bo, Rs, oil density) when they miss (#84); 1.0 = as characterised from the lab's data
    plus_mw_multiplier: float = 1.0          # on the plus fraction's molar mass (plus_mw stays the lab's)
    pseudo_tc_multiplier: float = 1.0        # on the critical temperature of every pseudo-component (_PC)
    pseudo_pc_multiplier: float = 1.0        # on the critical pressure of every pseudo-component (_PC)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Stage:
    pressure: float     # bar
    temperature: float  # degC


DEFAULT_SEPARATOR = [Stage(30.0, 40.0), Stage(P_SC, T_SC)]


# ---------------------------------------------------------------- fluid building
def build(spec: FluidSpec, pressure: float = 100.0):
    if spec.eos not in EOS_CLASSES:
        raise ValueError(f"eos must be one of {list(EOS_CLASSES)}")
    sys_ = getattr(_ts, EOS_CLASSES[spec.eos])(273.15 + spec.temperature_c, pressure)
    for name, mol in spec.composition.items():
        if mol > 0:
            sys_.addComponent(name, float(mol))
    for f in spec.tbp_fractions:
        if f["mol"] > 0:
            sys_.addTBPfraction(f["name"], float(f["mol"]), float(f["mw"]), float(f["density"]))
    if spec.plus_mol > 0:
        sys_.addPlusFraction(spec.plus_name, float(spec.plus_mol), float(spec.plus_mw * spec.plus_mw_multiplier),
                             float(spec.plus_density))
        ch = sys_.getCharacterization()
        ch.setLumpingModel("PVTlumpingModel")
        ch.getLumpingModel().setNumberOfPseudoComponents(int(spec.pseudo_components))
        ch.characterisePlusFraction()
        if spec.pseudo_tc_multiplier != 1.0 or spec.pseudo_pc_multiplier != 1.0:
            for i in range(sys_.getMaxNumberOfPhases()):
                ph = sys_.getPhase(i)
                for j in range(ph.getNumberOfComponents()):
                    c = ph.getComponent(j)
                    if str(c.getComponentName()).endswith("_PC"):
                        c.setTC(c.getTC() * spec.pseudo_tc_multiplier)
                        c.setPC(c.getPC() * spec.pseudo_pc_multiplier)
    sys_.setMixingRule("classic")
    if spec.kij_c1_plus is not None:
        _set_kij_c1_plus(sys_, float(spec.kij_c1_plus))
    sys_.useVolumeCorrection(bool(spec.volume_shift))
    sys_.init(0)
    return sys_


LBC_DEFAULT = [0.1023, 0.023364, 0.058533, -0.040758, 0.0093324]   # Lohrenz-Bray-Clark (1964)


def _viscosity_model(s, spec: FluidSpec):
    """Set the spec's oil viscosity model on a flashed system, just before its oil viscosity is read: LBC with the
    coefficients regressed to the lab's oil viscosity, or NeqSim's default. Only the oil: the gas keeps the default
    (no gas viscosity was regressed). A flash can replace a phase's physical properties (a single oil phase gets the
    default model back), so this is done after every flash whose oil viscosity is used."""
    oil = _liquid(s)
    if spec.lbc_parameters and oil is not None:
        pp = oil.getPhysicalProperties()
        pp.setViscosityModel("LBC")
        pp.setLbcParameters([float(x) for x in spec.lbc_parameters])
        oil.initPhysicalProperties()
    return s


def _set_kij_c1_plus(sys_, k: float):
    ph0 = sys_.getPhase(0)
    names = [str(ph0.getComponent(i).getComponentName()) for i in range(ph0.getNumberOfComponents())]
    if "methane" not in names:
        return
    c1 = names.index("methane")
    heavy = [i for i, n in enumerate(names) if n.endswith("_PC")]
    for ph in range(sys_.getMaxNumberOfPhases()):
        mr = sys_.getPhase(ph).getMixingRule()
        for j in heavy:
            mr.setBinaryInteractionParameter(c1, j, k)
            mr.setBinaryInteractionParameter(j, c1, k)


def _flash(s, p: float, t_c: float):
    s.setPressure(float(p))
    s.setTemperature(273.15 + float(t_c))
    _Ops(s).TPflash()
    s.initProperties()
    return s


def _phase(s, kind: str):
    return s.getPhase(kind) if s.hasPhaseType(kind) else None


def _liquid(s):
    """The oil-like phase (NeqSim may label a single dense phase 'oil' or 'gas')."""
    if s.hasPhaseType("oil"):
        return s.getPhase("oil")
    return s.getPhase(0) if s.getNumberOfPhases() == 1 else None


def _volume(ph) -> float:
    """A phase's volume, m3, with the Peneloux volume shift when the spec has it on (getVolume leaves the shift
    out; getDensity uses it): every Bo, Rs, Bg and relative volume then agrees with the densities."""
    return float(ph.getCorrectedVolume())


def _total_volume(s) -> float:
    return sum(_volume(s.getPhase(i)) for i in range(s.getNumberOfPhases()))


def components(spec: FluidSpec) -> list[dict]:
    """The characterised components (after plus-fraction splitting and lumping): name, mol %, molar mass g/mol."""
    ph = build(spec).getPhase(0)
    return [{"name": str(ph.getComponent(i).getComponentName()), "mol_percent": 100.0 * ph.getComponent(i).getz(),
             "mw_g_mol": 1000.0 * ph.getComponent(i).getMolarMass(),
             "pseudo": str(ph.getComponent(i).getComponentName()).endswith("_PC")}
            for i in range(ph.getNumberOfComponents())]


def phase_envelope(spec: FluidSpec) -> dict:
    """P-T phase envelope (degC, bar): bubble and dew branches, cricondenbar and cricondentherm."""
    ops = _Ops(build(spec))
    ops.calcPTphaseEnvelope()

    def branch(t_key, p_key):
        return [(t - 273.15, p) for t, p in zip(list(ops.get(t_key)), list(ops.get(p_key)))
                if not (math.isnan(t) or math.isnan(p))]

    def point(key):
        t, p = list(ops.get(key))[:2]
        return {"temperature_c": t - 273.15, "pressure": p}

    return {"bubble": branch("bubT", "bubP"), "dew": branch("dewT", "dewP"),
            "cricondenbar": point("cricondenbar"), "cricondentherm": point("cricondentherm")}


def saturation_pressure(spec: FluidSpec) -> float:
    s = build(spec)
    sim = jneqsim.pvtsimulation.simulation.SaturationPressure(s)
    sim.run()
    return float(sim.getSaturationPressure())


# ---------------------------------------------------------------- separator train
def separator_flash(oil_system, stages: list[Stage]) -> dict:
    """Flash an oil composition through separator stages to stock tank.

    Returns stock-tank oil volume (m3 at SC), separator gas volume at SC (m3), and densities.
    """
    s = oil_system.clone()
    gas_vol_sc = 0.0
    gas_mass = 0.0
    for st in stages:
        _flash(s, st.pressure, st.temperature)
        g = _phase(s, "gas")
        if g is not None and s.getNumberOfPhases() > 1:
            gsys = s.phaseToSystem("gas")
            _flash(gsys, P_SC, T_SC)
            for i in range(gsys.getNumberOfPhases()):  # liquid dropped at SC is counted as gas mass (small)
                ph = gsys.getPhase(i)
                gas_vol_sc += _volume(ph) if i == 0 else 0.0
                gas_mass += ph.getNumberOfMolesInPhase() * ph.getMolarMass()
            s = s.phaseToSystem("oil")
        elif g is not None:  # all gas: nothing left as oil
            return {"sto_volume": 0.0, "gas_volume_sc": gas_vol_sc, "sto_density": None, "gas_density_sc": None}
    _flash(s, P_SC, T_SC)
    oil = _liquid(s)
    if s.getNumberOfPhases() > 1 and _phase(s, "gas") is not None:  # last bit of gas at SC
        g = s.getPhase("gas")
        gas_vol_sc += _volume(g)
        gas_mass += g.getNumberOfMolesInPhase() * g.getMolarMass()
    return {
        "sto_volume": _volume(oil),
        "gas_volume_sc": gas_vol_sc,
        "sto_density": oil.getDensity("kg/m3"),
        "gas_density_sc": gas_mass / gas_vol_sc if gas_vol_sc > 0 else None,
    }


def separator_test(spec: FluidSpec, stages: list[Stage] | None = None) -> dict:
    """GOR (sm3/sm3), Bo at bubble point (rm3/sm3) and stock-tank densities from the separator train."""
    stages = stages or DEFAULT_SEPARATOR
    psat = saturation_pressure(spec)
    s = _flash(build(spec), psat + 0.01, spec.temperature_c)
    v_res = _total_volume(s)
    sep = separator_flash(s, stages)
    api = 141.5 / (sep["sto_density"] / 999.0) - 131.5
    return {"psat_bar": psat, "gor_sm3_sm3": sep["gas_volume_sc"] / sep["sto_volume"],
            "bo_at_pb": v_res / sep["sto_volume"], "sto_density": sep["sto_density"],
            "gas_density_sc": sep["gas_density_sc"], "api": api}


# ---------------------------------------------------------------- lab experiments
def simulate_cce(spec: FluidSpec, pressures: list[float]) -> list[dict]:
    """Constant composition expansion: relative volume V/Vsat (and Y-function below Psat)."""
    psat = saturation_pressure(spec)
    base = build(spec)
    v_sat = _total_volume(_flash(base.clone(), psat + 0.01, spec.temperature_c))
    out = []
    for p in pressures:
        v = _total_volume(_flash(base.clone(), p, spec.temperature_c))
        rv = v / v_sat
        row = {"pressure": p, "relative_volume": rv}
        if p < psat and rv > 1:
            row["y_function"] = (psat - p) / (p * (rv - 1))
        out.append(row)
    return out


# Standard volume of one mole of gas as PVT labs count it: ideal gas at standard conditions (m3/mol)
V_SC_IDEAL = 8.314462618 * (273.15 + T_SC) / (P_SC * 1e5)


def simulate_dl(spec: FluidSpec, pressures: list[float]) -> list[dict]:
    """Differential liberation at reservoir T: Rs_D and Bo_D relative to residual oil at SC.

    The gas liberated at each stage is counted as PVT labs count it (#82): every mole of it, as ideal gas at standard
    conditions, including what would condense at standard conditions (labs measure the gas and the liquid dropping
    out of it, and report them together: "liquid dropout included"). Two lab reports' own Bo, density and liberated
    gas molecular weights give their Rs this way to 0.3-0.4% (two North Sea lab reports, #58). Counting only what is still
    gas at standard conditions undercounts the rich gas of the last stages. The black-oil Rs (PVTO) is a different
    quantity: the gas a separator train gives, counted as gas."""
    psat = saturation_pressure(spec)
    steps = sorted({float(p) for p in pressures if p < psat} | {P_SC}, reverse=True)
    s = _flash(build(spec), psat + 0.01, spec.temperature_c)
    records = [{"pressure": psat, "oil_volume": _volume(_liquid(s)), "gas_sc": 0.0, "gas_mw": None,
                "oil_density": _liquid(s).getDensity("kg/m3")}]
    for p in steps:
        _flash(s, p, spec.temperature_c)
        gas_sc, gas_mw = 0.0, None
        if s.getNumberOfPhases() > 1 and _phase(s, "gas") is not None:
            g = s.phaseToSystem("gas")
            gas_sc = g.getTotalNumberOfMoles() * V_SC_IDEAL
            gas_mw = 1000.0 * g.getMolarMass()
            s = s.phaseToSystem("oil")
            _flash(s, p, spec.temperature_c)
        records.append({"pressure": p, "oil_volume": _volume(_liquid(s)), "gas_sc": gas_sc, "gas_mw": gas_mw,
                        "oil_density": _liquid(s).getDensity("kg/m3")})
    resid = _flash(s.clone(), P_SC, T_SC)
    v_resid = _volume(_liquid(resid))
    out, cum_below = [], 0.0
    for rec in reversed(records):          # from lowest pressure up
        out.append({"pressure": rec["pressure"], "rs_d": cum_below / v_resid,
                    "bo_d": rec["oil_volume"] / v_resid, "oil_density": rec["oil_density"],
                    "gas_mw": rec["gas_mw"]})          # g/mol of the gas liberated on reaching this pressure
        cum_below += rec["gas_sc"]
    out.reverse()
    return out


def simulate_viscosity(spec: FluidSpec, pressures: list[float]) -> list[dict]:
    """Oil (and gas, if present) viscosity of the reservoir fluid at reservoir T."""
    base = build(spec)
    out = []
    for p in pressures:
        s = _viscosity_model(_flash(base.clone(), p, spec.temperature_c), spec)
        oil, gas = _liquid(s), _phase(s, "gas") if s.getNumberOfPhases() > 1 else None
        out.append({"pressure": p, "mu_o": oil.getViscosity("cP") if oil else None,
                    "mu_g": gas.getViscosity("cP") if gas is not None else None})
    return out


# ---------------------------------------------------------------- tuning
def tune_psat(spec: FluidSpec, psat_lab: float, tol: float = 0.002, max_iter: int = 50,
              k_range: tuple[float, float] = (-0.10, 0.30)) -> tuple[FluidSpec, dict]:
    """Match the lab saturation pressure by adjusting the methane / C7+ binary interaction
    coefficient (bisection; Psat rises monotonically with it)."""
    if spec.plus_mol <= 0:
        raise ValueError("tuning Psat needs a plus fraction")

    def psat_at(k):
        return saturation_pressure(FluidSpec(**{**spec.to_dict(), "kij_c1_plus": k}))

    before = saturation_pressure(spec)
    lo, hi = k_range
    p_lo, p_hi = psat_at(lo), psat_at(hi)
    if not p_lo <= psat_lab <= p_hi:
        raise ValueError(f"cannot reach Psat {psat_lab:.1f} bar: the C1-C7+ interaction coefficient range "
                         f"{lo}..{hi} gives {p_lo:.1f}-{p_hi:.1f} bar; check the composition or lab data")
    mid, p_mid = lo, p_lo
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        p_mid = psat_at(mid)
        if abs(p_mid - psat_lab) / psat_lab < tol:
            break
        if p_mid < psat_lab:
            lo = mid
        else:
            hi = mid
    tuned = FluidSpec(**{**spec.to_dict(), "kij_c1_plus": round(mid, 6)})
    after = saturation_pressure(tuned)
    return tuned, {"parameter": "kij_c1_plus", "before": spec.kij_c1_plus, "after": tuned.kij_c1_plus,
                   "psat_lab": psat_lab, "psat_before": before, "psat_after": after,
                   "psat_error_before": (before - psat_lab) / psat_lab, "psat_error_after": (after - psat_lab) / psat_lab}


def tune_viscosity(spec: FluidSpec, lab: list[dict], max_nfev: int = 400) -> tuple[FluidSpec, dict]:
    """Match the lab oil viscosity (reservoir fluid at reservoir T) with LBC: its five dense-fluid coefficients
    regressed by least squares on the relative errors, starting from LBC's own (1964). The phase equilibrium is
    not touched (Psat, Bo and Rs stay as they are): each lab pressure is flashed once and only the viscosity
    model's coefficients change. Returns the spec with lbc_parameters and a report."""
    import numpy as np
    from scipy.optimize import least_squares

    rows = [r for r in lab if r.get("mu_o")]
    if len(rows) < 5:
        raise ValueError(f"regressing LBC's five coefficients needs at least 5 lab viscosity points, not {len(rows)}")
    pressures, measured = [float(r["pressure"]) for r in rows], np.array([float(r["mu_o"]) for r in rows])
    base = build(spec)
    oils = [_liquid(_flash(base.clone(), p, spec.temperature_c)) for p in pressures]

    def mu(params):
        out = []
        for oil in oils:
            pp = oil.getPhysicalProperties()
            pp.setViscosityModel("LBC")
            pp.setLbcParameters([float(x) for x in params])
            oil.initPhysicalProperties()
            out.append(oil.getViscosity("cP"))
        return np.array(out)

    def errors(model):
        return [(m - v) / v for m, v in zip(model, measured)]

    before = errors([r["mu_o"] for r in simulate_viscosity(spec, pressures)])
    fit = least_squares(lambda x: (mu(x) - measured) / measured, LBC_DEFAULT, diff_step=1e-3, max_nfev=max_nfev)
    tuned = FluidSpec(**{**spec.to_dict(), "lbc_parameters": [round(float(x), 8) for x in fit.x]})
    after = errors([r["mu_o"] for r in simulate_viscosity(tuned, pressures)])
    return tuned, {"parameter": "lbc_parameters", "points": len(rows), "lbc_parameters": tuned.lbc_parameters,
                   "max_error_before": float(max(before, key=abs)), "max_error_after": float(max(after, key=abs))}


def compare_dl(spec: FluidSpec, lab_dl: list[dict], dl: list[dict] | None = None) -> list[dict]:
    """The model's DL at the lab's pressures, row by row with the lab's: relative errors of Bo, Rs and oil density
    (None where the lab gives no value; Rs only where the lab's is above 0). The lab's first point, if it lies above
    the model's Psat (within the Psat tolerance), is compared with the model's saturated oil. dl: the model's DL
    already simulated at the lab's pressures (simulate_dl), to save simulating it again."""
    dl = dl if dl is not None else simulate_dl(spec, [d["pressure"] for d in lab_dl])
    model = {round(r["pressure"], 3): r for r in dl}
    at_psat = max(dl, key=lambda r: r["pressure"])
    rows = []
    for d in lab_dl:
        m = model.get(round(float(d["pressure"]), 3))
        if not m and float(d["pressure"]) >= at_psat["pressure"]:
            m = at_psat
        if not m:
            continue
        rel = lambda k, mk: (m[mk] - d[k]) / d[k] if d.get(k) else None  # noqa: E731
        rows.append({"pressure": float(d["pressure"]), "lab": d, "model": m, "bo": rel("bo", "bo_d"),
                     "rs": rel("rs", "rs_d") if (d.get("rs") or 0) > 0 else None,
                     "oil_density": rel("oil_density", "oil_density")})
    return rows


def _worst(rows: list[dict]) -> dict:
    pick = lambda k: max((x[k] for x in rows if x[k] is not None), key=abs, default=None)  # noqa: E731
    return {"bo": pick("bo"), "rs": pick("rs"), "oil_density": pick("oil_density")}


# Bounds of the Bo/Rs regression: wide enough for a characterisation's usual error, narrow enough to stay physical
BO_RS_BOUNDS = {"kij_c1_plus": (-0.10, 0.30), "plus_mw_multiplier": (0.85, 1.15),
                "pseudo_tc_multiplier": (0.90, 1.10), "pseudo_pc_multiplier": (0.80, 1.20)}


class _Matched(Exception):
    """Raised inside the least squares once Psat, Bo and Rs are well within tolerance: no need to go further."""


def regress_bo_rs(spec: FluidSpec, psat_lab: float, lab_dl: list[dict], tolerances: dict | None = None,
                  max_nfev: int = 30) -> tuple[FluidSpec, dict]:
    """Match the lab DL (Bo, Rs, oil density) and Psat together (#84): least squares on the C1 / plus-fraction kij,
    the plus fraction's molar mass and the pseudo-components' critical temperature and pressure (multipliers, within
    BO_RS_BOUNDS). Psat is weighted heavily so it stays matched, and is tuned again at the end (kij) to its usual
    precision. Rs below 30 sm3/m3 counts as an absolute error (over 30), so the last stages' small Rs don't dominate.

    Each evaluation is one DL simulation (its Psat comes with it). The fit stops as soon as Psat, Bo and Rs are well
    within their tolerances (half for Psat, 70 % for Bo and Rs, so the final Psat tuning keeps them in), or when it
    stops improving (lab data no fluid can match: it gives up early rather than spending its evaluations), and
    returns the best point it saw. Returns the regressed spec and a report: each parameter before and after, those at
    a bound, and the largest Bo and Rs errors before and after."""
    import numpy as np
    from scipy.optimize import least_squares

    tol = {"psat": 0.02, "bo": 0.02, "rs": 0.03, **(tolerances or {})}
    names = list(BO_RS_BOUNDS)
    x0 = [spec.kij_c1_plus if spec.kij_c1_plus is not None else 0.0, spec.plus_mw_multiplier,
          spec.pseudo_tc_multiplier, spec.pseudo_pc_multiplier]
    x0 = [min(max(v, BO_RS_BOUNDS[n][0]), BO_RS_BOUNDS[n][1]) for n, v in zip(names, x0)]
    pressures = [d["pressure"] for d in lab_dl]
    size = 1 + 3 * len(lab_dl)
    best = {"cost": float("inf"), "x": list(x0), "evaluations": 0}

    def at(x) -> FluidSpec:
        return FluidSpec(**{**spec.to_dict(), **{n: float(v) for n, v in zip(names, x)}})

    def residuals(x):
        best["evaluations"] += 1
        try:
            dl = simulate_dl(at(x), pressures)
            psat = max(r["pressure"] for r in dl)
            rows = compare_dl(None, lab_dl, dl)
        except Exception:                      # a flash that fails far from the answer: steer away from it
            return np.full(size, 10.0)
        r = [10.0 * (psat - psat_lab) / psat_lab]
        for row in rows:
            d, m = row["lab"], row["model"]
            r += [row["bo"] or 0.0,
                  (m["rs_d"] - d["rs"]) / max(d["rs"], 30.0) if d.get("rs") is not None else 0.0,
                  0.5 * (row["oil_density"] or 0.0)]
        r = np.array(r + [0.0] * (size - len(r)))
        cost = float(r @ r)
        if cost < best["cost"]:
            best.update(cost=cost, x=[float(v) for v in x])
        w = _worst(rows)
        if (abs(psat - psat_lab) / psat_lab <= 0.5 * tol["psat"]
                and all(w[k] is None or abs(w[k]) <= 0.7 * tol[k] for k in ("bo", "rs"))):
            raise _Matched
        return r

    before = _worst(compare_dl(spec, lab_dl))
    try:
        fit = least_squares(residuals, x0, bounds=([BO_RS_BOUNDS[n][0] for n in names],
                                                   [BO_RS_BOUNDS[n][1] for n in names]),
                            diff_step=1e-3, x_scale="jac", ftol=1e-3, xtol=1e-3, max_nfev=max_nfev)
        del fit
    except _Matched:
        pass
    regressed, _ = tune_psat(at(best["x"]), psat_lab)
    after = _worst(compare_dl(regressed, lab_dl))
    params = {n: {"before": float(v0), "after": float(getattr(regressed, n)), "bounds": list(BO_RS_BOUNDS[n])}
              for n, v0 in zip(names, x0)}
    at_bound = [n for n, p in params.items() if n != "kij_c1_plus"
                and min(abs(p["after"] - p["bounds"][0]), abs(p["after"] - p["bounds"][1])) < 1e-3]
    return regressed, {"parameters": params, "at_bound": at_bound, "points": len(lab_dl),
                       "max_error_before": before, "max_error_after": after, "evaluations": best["evaluations"]}


# ---------------------------------------------------------------- summary PVT: Psat, GOR, Bo without a DL (#231)
LIGHT_ENDS = ("nitrogen", "CO2", "H2S", "methane", "ethane", "propane", "i-butane", "n-butane", "i-pentane",
              "n-pentane", "n-hexane")
RECOMBINATION_BOUNDS = (0.3, 4.0)       # on the light ends' moles: from removing most gas to four times as much
KIJ_USUAL = 0.10                        # a C1-C7+ kij beyond +-0.10 to reach Psat: the composition likely doesn't fit


def recombined(spec: FluidSpec, factor: float) -> FluidSpec:
    """The fluid with its light ends (N2 to C6) multiplied by factor, in their own proportions, its oil (the SCN and
    plus fractions) unchanged: more or less gas recombined with the same oil, as a lab recombines at a GOR."""
    comp = {k: (v * factor if k in LIGHT_ENDS else v) for k, v in spec.composition.items()}
    return FluidSpec(**{**spec.to_dict(), "composition": comp})


def summary_errors(spec: FluidSpec, psat_lab: float, gor: float | None, bo: float | None,
                   stages: list[Stage] | None = None) -> dict:
    """Relative errors of Psat, the separator GOR and Bo at Pb against the measured (None where not measured)."""
    r = separator_test(spec, stages)
    return {"psat": (r["psat_bar"] - psat_lab) / psat_lab,
            "gor": (r["gor_sm3_sm3"] - gor) / gor if gor else None,
            "bo_fb": (r["bo_at_pb"] - bo) / bo if bo else None,
            "model": {"psat": r["psat_bar"], "gor": r["gor_sm3_sm3"], "bo_fb": r["bo_at_pb"]}}


def recombine_to_gor(spec: FluidSpec, psat_lab: float, gor: float, stages: list[Stage] | None = None,
                     tol: float = 0.03, max_iter: int = 25) -> tuple[FluidSpec, dict]:
    """Match the measured separator GOR by recombination (#231): the light ends (N2 to C6) scaled against the oil
    (recombined), Psat tuned again (kij) at each step. The GOR rises with the gas, so a bisection on the factor's
    logarithm, within RECOMBINATION_BOUNDS, to half the GOR tolerance. A factor whose Psat is out of the kij's reach
    narrows the range. Raises ValueError, saying the GOR reached, when the measured one is out of reach."""
    import math

    def at(f):
        tuned, _ = tune_psat(recombined(spec, f), psat_lab)
        return tuned, separator_test(tuned, stages)["gor_sm3_sm3"]

    lo, hi = math.log(RECOMBINATION_BOUNDS[0]), math.log(RECOMBINATION_BOUNDS[1])
    reached, best = [], None
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        try:
            tuned, g = at(math.exp(mid))
        except ValueError:                  # Psat out of the kij's reach: too much gas, or too little
            low_k = FluidSpec(**{**recombined(spec, math.exp(mid)).to_dict(), "kij_c1_plus": -0.10})
            if saturation_pressure(low_k) > psat_lab:
                hi = mid                    # Psat too high even at the lowest kij: too much gas
            else:
                lo = mid
            continue
        reached.append((math.exp(mid), g))
        if best is None or abs(g - gor) < abs(best[1] - gor):
            best = (math.exp(mid), g, tuned)
        if abs(g - gor) / gor <= 0.5 * tol:
            break
        if g < gor:
            lo = mid
        else:
            hi = mid
    if best is None or abs(best[1] - gor) / gor > tol:
        span = f"{min(g for _, g in reached):.0f} to {max(g for _, g in reached):.0f}" if reached else "none"
        raise ValueError(f"cannot reach GOR {gor:.0f} sm3/sm3 by recombination at Psat {psat_lab:.1f} bar: the light "
                         f"ends x{RECOMBINATION_BOUNDS[0]} to x{RECOMBINATION_BOUNDS[1]} give GOR {span}; check the "
                         f"composition, Psat and GOR")
    f, g, tuned = best
    before = summary_errors(tune_psat(spec, psat_lab)[0], psat_lab, gor, None, stages)["model"]["gor"]
    return tuned, {"light_ends_factor": f, "gor_before": before, "gor_after": g, "gor_measured": gor,
                   "kij_after": tuned.kij_c1_plus,
                   "light_ends_mol_pct_before": 100 * sum(v for k, v in spec.composition.items() if k in LIGHT_ENDS)
                   / (sum(spec.composition.values()) + sum(t["mol"] for t in spec.tbp_fractions) + spec.plus_mol),
                   "light_ends_mol_pct_after": 100 * sum(v for k, v in tuned.composition.items() if k in LIGHT_ENDS)
                   / (sum(tuned.composition.values()) + sum(t["mol"] for t in tuned.tbp_fractions) + tuned.plus_mol)}


def regress_summary(spec: FluidSpec, psat_lab: float, gor: float | None, bo: float | None,
                    stages: list[Stage] | None = None, tolerances: dict | None = None,
                    max_nfev: int = 30) -> tuple[FluidSpec, dict]:
    """Match Psat, the separator GOR and Bo at Pb together, without a DL (#231): the least squares of regress_bo_rs on
    the same parameters within BO_RS_BOUNDS (kij, the plus fraction's molar mass, the pseudo-components' Tc and Pc),
    with one residual each for Psat (weighted heavily), GOR and Bo. Stops once all are well within tolerance, and
    returns the best point seen, Psat tuned again at the end."""
    import numpy as np
    from scipy.optimize import least_squares

    tol = {"psat": 0.02, "bo": 0.02, "rs": 0.03, **(tolerances or {})}
    tol_gor = tol.get("gor", tol["rs"])
    names = list(BO_RS_BOUNDS)
    x0 = [spec.kij_c1_plus if spec.kij_c1_plus is not None else 0.0, spec.plus_mw_multiplier,
          spec.pseudo_tc_multiplier, spec.pseudo_pc_multiplier]
    x0 = [min(max(v, BO_RS_BOUNDS[n][0]), BO_RS_BOUNDS[n][1]) for n, v in zip(names, x0)]
    best = {"cost": float("inf"), "x": list(x0), "evaluations": 0}

    def at(x) -> FluidSpec:
        return FluidSpec(**{**spec.to_dict(), **{n: float(v) for n, v in zip(names, x)}})

    def residuals(x):
        best["evaluations"] += 1
        try:
            e = summary_errors(at(x), psat_lab, gor, bo, stages)
        except Exception:
            return np.full(3, 10.0)
        r = np.array([10.0 * e["psat"], e["gor"] or 0.0, e["bo_fb"] or 0.0])
        cost = float(r @ r)
        if cost < best["cost"]:
            best.update(cost=cost, x=[float(v) for v in x])
        if (abs(e["psat"]) <= 0.5 * tol["psat"] and (e["gor"] is None or abs(e["gor"]) <= 0.7 * tol_gor)
                and (e["bo_fb"] is None or abs(e["bo_fb"]) <= 0.7 * tol["bo"])):
            raise _Matched
        return r

    before = summary_errors(spec, psat_lab, gor, bo, stages)
    try:
        least_squares(residuals, x0, bounds=([BO_RS_BOUNDS[n][0] for n in names], [BO_RS_BOUNDS[n][1] for n in names]),
                      diff_step=1e-3, x_scale="jac", ftol=1e-3, xtol=1e-3, max_nfev=max_nfev)
    except _Matched:
        pass
    regressed, _ = tune_psat(at(best["x"]), psat_lab)
    after = summary_errors(regressed, psat_lab, gor, bo, stages)
    params = {n: {"before": float(v0), "after": float(getattr(regressed, n)), "bounds": list(BO_RS_BOUNDS[n])}
              for n, v0 in zip(names, x0)}
    at_bound = [n for n, p in params.items() if n != "kij_c1_plus"
                and min(abs(p["after"] - p["bounds"][0]), abs(p["after"] - p["bounds"][1])) < 1e-3]
    pick = lambda e: {"gor": e["gor"], "bo_fb": e["bo_fb"]}  # noqa: E731
    return regressed, {"parameters": params, "at_bound": at_bound, "max_error_before": pick(before),
                       "max_error_after": pick(after), "evaluations": best["evaluations"]}


# ---------------------------------------------------------------- black-oil tables
def pressure_grid(p_min: float, p_max: float, psat: float, n: int = 12) -> list[float]:
    """Grid from p_min to p_max that contains Psat exactly."""
    below = max(2, round(n * (psat - p_min) / (p_max - p_min))) if psat > p_min else 0
    above = max(2, n - below)
    lo = [p_min + (psat - p_min) * i / below for i in range(below)] if below else []
    hi = [psat + (p_max - psat) * i / above for i in range(above + 1)]
    return [round(p, 4) for p in lo] + [psat] + [round(p, 4) for p in hi[1:]]  # Psat kept exact


def mccain_water(t_c: float, p_bar: float, salinity_ppm: float = 0.0) -> dict:
    """PVTW at a reference pressure from McCain (1990) correlations."""
    tf = t_c * 9 / 5 + 32
    p_psi = p_bar * 14.5038
    dvwt = -1.0001e-2 + 1.33391e-4 * tf + 5.50654e-7 * tf ** 2
    dvwp = -1.95301e-9 * p_psi * tf - 1.72834e-13 * p_psi ** 2 * tf - 3.58922e-7 * p_psi - 2.25341e-10 * p_psi ** 2
    bw = (1 + dvwt) * (1 + dvwp)
    s = salinity_ppm / 1e4  # wt %
    a = 109.574 - 8.40564 * s + 0.313314 * s ** 2 + 8.72213e-3 * s ** 3
    b = -1.12166 + 2.63951e-2 * s - 6.79461e-4 * s ** 2 - 5.47119e-5 * s ** 3 + 1.55586e-6 * s ** 4
    mu1 = a * tf ** b
    mu = mu1 * (0.9994 + 4.0295e-5 * p_psi + 3.1062e-9 * p_psi ** 2)
    cw = 1.0 / (7.033 * p_psi + 541.5 * s - 537.0 * tf + 403300.0) * 14.5038  # 1/bar (Osif)
    rho_sc = 999.0 * (1 + 0.00695 * s)  # approx brine density at SC, kg/m3
    return {"p_ref": p_bar, "bw": bw, "cw": cw, "mu_w": mu, "viscosibility": 0.0, "density_sc": rho_sc}


def generate_black_oil(spec: FluidSpec, p_min: float, p_max: float, *, n: int = 12,
                       stages: list[Stage] | None = None, salinity_ppm: float = 0.0,
                       p_ref_water: float | None = None) -> dict:
    """Generate PVTO, PVDG, PVTW and DENSITY rows in the data server's table shape."""
    stages = stages or DEFAULT_SEPARATOR
    t = spec.temperature_c
    psat = saturation_pressure(spec)
    if not p_min < psat:
        raise ValueError(f"p_min {p_min} must be below Psat {psat:.1f} bar")
    p_max = max(p_max, psat * 1.1)
    grid = pressure_grid(p_min, p_max, psat, n)
    sat_ps = sorted([p for p in grid if p <= psat + 1e-9], reverse=True)   # Psat first, then down
    above_all = [p for p in grid if p > psat + 1e-9]

    s = _flash(build(spec), psat + 0.01, t)   # single-phase at bubble point
    oils = []  # (p_sat_i, oil_system at p_sat_i)
    gases = []  # (p, gas_system at p)
    for i, p in enumerate(sat_ps):
        if i > 0:
            _flash(s, p, t)
            if s.getNumberOfPhases() > 1 and _phase(s, "gas") is not None:
                gases.append((p, s.phaseToSystem("gas")))
                s = s.phaseToSystem("oil")
                _flash(s, p, t)
        oils.append((p, s.clone()))

    pvto = []
    for p_i, oil in oils:
        sep = separator_flash(oil, stages)
        v_sto = sep["sto_volume"]
        rs = sep["gas_volume_sc"] / v_sto
        o = _viscosity_model(_flash(oil.clone(), p_i, t), spec)
        pvto.append({"rs": rs, "pressure": p_i, "bo": _total_volume(o) / v_sto,
                     "mu_o": _liquid(o).getViscosity("cP"), "is_saturated": 1})
        for p_u in [p for p in grid if p > p_i + 1e-9]:
            u = _viscosity_model(_flash(oil.clone(), p_u, t), spec)
            pvto.append({"rs": rs, "pressure": p_u, "bo": _total_volume(u) / v_sto,
                         "mu_o": _liquid(u).getViscosity("cP"), "is_saturated": 0})
    pvto.sort(key=lambda r: (r["rs"], r["pressure"]))

    # gas: equilibrium gas below Psat; above Psat compress the gas found just below Psat
    pvdg = []
    def gas_row(gsys, p):
        g = _flash(gsys.clone(), p, t)
        v_res = _total_volume(g)
        sc = _flash(gsys.clone(), P_SC, T_SC)
        v_sc = _volume(sc.getPhase(0))
        ph = _phase(g, "gas") or g.getPhase(0)
        return {"pressure": p, "bg": v_res / v_sc, "mu_g": ph.getViscosity("cP")}
    for p, gsys in gases:
        pvdg.append(gas_row(gsys, p))
    if gases:
        first_gas = max(gases, key=lambda x: x[0])[1]
        for p in [psat] + above_all:
            pvdg.append(gas_row(first_gas, p))
    pvdg.sort(key=lambda r: r["pressure"])

    st = separator_flash(_flash(build(spec), psat + 0.01, t), stages)
    water = mccain_water(t, p_ref_water or psat, salinity_ppm)
    tables = {
        "pvto": [{k: (round(v, 8) if isinstance(v, float) else v) for k, v in r.items()} for r in pvto],
        "pvdg": [{k: round(v, 8) for k, v in r.items()} for r in pvdg],
        "pvtw": [{k: round(water[k], 10) for k in ("p_ref", "bw", "cw", "mu_w", "viscosibility")}],
        "density": [{"oil": round(st["sto_density"], 4), "water": round(water["density_sc"], 4),
                     "gas": round(st["gas_density_sc"], 6)}],
    }
    summary = {"psat_bar": psat, "rs_at_pb": max(r["rs"] for r in pvto if r["is_saturated"]),
               "bo_at_pb": max((r for r in pvto if r["is_saturated"]), key=lambda r: r["rs"])["bo"],
               "sto_density": st["sto_density"], "pressure_grid": grid,
               "assumptions": ["depletion at reservoir T, oil flashed through separator train for Rs/Bo",
                               "PVDG from equilibrium gas (dry gas; condensate dropped at SC ignored); "
                               "gas above Psat extrapolated by compressing the first liberated gas",
                               f"PVTW from McCain correlations at {salinity_ppm:g} ppm",
                               "units METRIC"]}
    return {"tables": tables, "summary": summary}
