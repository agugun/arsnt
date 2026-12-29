"""PVT engine MCP server (NeqSim). Computes only; persisting is the data server's job.

    arsnt-pvt [--config arsnt.toml]

Fluids are cached by fluid_handle (in this process). Each result carries the fluid spec, so
the fluid modeler can store it in the model's spec_json and rebuild it later.
"""
from __future__ import annotations

import argparse
import functools
import threading
import uuid

from mcp.server.mcpserver import MCPServer

from ..core import config as cfgmod
from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..pvt import engine, tuning_evidence, tuning_pairs
from ..pvt.defaults import DEFAULT_STAGES, default_spec
from ..pvt.scn import complete_scn, scn_number


class PVTService:
    def __init__(self, cfg: cfgmod.Config | None = None):
        self.cfg = cfg
        self.fluids: dict[str, engine.FluidSpec] = {}
        self.lock = threading.Lock()

    def _spec(self, handle: str) -> engine.FluidSpec:
        if handle not in self.fluids:
            raise ToolError(NOT_FOUND, f"unknown fluid_handle '{handle}'; call characterize first")
        return self.fluids[handle]

    def _store(self, spec: engine.FluidSpec) -> str:
        h = uuid.uuid4().hex[:8]
        self.fluids[h] = spec
        return h

    @staticmethod
    def _stages(stages):
        if not stages:
            return list(DEFAULT_STAGES)
        try:
            return [engine.Stage(float(s["pressure"]), float(s["temperature"])) for s in stages]
        except (KeyError, TypeError, ValueError) as e:
            raise ToolError(INVALID_INPUT, "stages must be a list of {pressure (bar), temperature (degC)}") from e

    # ------------------------------------------------------------ tools
    def characterize(self, composition: dict | None = None, plus_fraction: dict | None = None,
                     temperature_c: float | None = None, eos: str | None = None, volume_shift: bool | None = None,
                     pseudo_components: int | None = None, use_default: bool = False,
                     scn_fractions: list | None = None) -> dict:
        """Build an EOS fluid. composition: {NeqSim name: mol %}; plus_fraction: {name, mol_percent,
        mw_g_mol, sg}; scn_fractions: the lab's single carbon numbers between C6 and the plus fraction,
        [{name: "C7", mol_percent, mw_g_mol, sg}] (a missing MW or SG takes the generalized value, listed in
        `generalized`). Unset EOS options use the config defaults. use_default=true gives the built-in demo oil."""
        if self.cfg and self.cfg.unit_system != "METRIC":
            raise ToolError(INVALID_INPUT, "only METRIC units are supported by the PVT engine so far")
        if use_default:
            spec = default_spec()
        else:
            if not composition or temperature_c is None:
                raise ToolError(INVALID_INPUT, "composition and temperature_c are required (or use_default=true)")
            pf = plus_fraction or {}
            d = self.cfg
            bad = [r.get("name") for r in scn_fractions or [] if scn_number(r.get("name", "")) is None]
            if bad:
                raise ToolError(INVALID_INPUT, f"scn_fractions must be single carbon numbers C7-C29, not {bad}")
            scn, generalized = complete_scn(scn_fractions)
            spec = engine.FluidSpec(
                composition={k: float(v) for k, v in composition.items()},
                tbp_fractions=[{"name": r["name"].upper(), "mol": float(r["mol_percent"]),
                                "mw": float(r["mw_g_mol"]) / 1000.0, "density": float(r["sg"])} for r in scn],
                plus_name=pf.get("name", "C7"), plus_mol=float(pf.get("mol_percent", 0.0)),
                plus_mw=float(pf.get("mw_g_mol", 200.0)) / 1000.0, plus_density=float(pf.get("sg", 0.85)),
                temperature_c=float(temperature_c),
                eos=eos or (d.eos if d else "PR"),
                volume_shift=volume_shift if volume_shift is not None else (d.volume_shift if d else True),
                pseudo_components=pseudo_components or (d.pseudo_components if d else 6))
        total = sum(spec.composition.values()) + sum(f["mol"] for f in spec.tbp_fractions) + spec.plus_mol
        if not 99.0 <= total <= 101.0:
            raise ToolError(INVALID_INPUT, f"composition sums to {total:.2f} mol %, expected 100")
        try:
            psat = engine.saturation_pressure(spec)
        except Exception as e:  # noqa: BLE001  (Java exceptions surface here)
            raise ToolError(INVALID_INPUT, f"NeqSim could not build this fluid: {e}") from e
        h = self._store(spec)
        return {"ok": True, "fluid_handle": h, "spec": spec.to_dict(), "psat_bar": psat,
                "generalized": [] if use_default else generalized,
                "spoken_summary": f"Fluid characterised with {spec.eos}; saturation pressure {psat:.0f} bar "
                                  f"at {spec.temperature_c:.0f} degrees C."}

    def saturation_pressure(self, fluid_handle: str) -> dict:
        """Saturation (bubble) pressure at reservoir temperature, bar."""
        p = engine.saturation_pressure(self._spec(fluid_handle))
        return {"ok": True, "psat_bar": p, "spoken_summary": f"Saturation pressure {p:.0f} bar."}

    def simulate_separator(self, fluid_handle: str, stages: list[dict] | None = None) -> dict:
        """Separator test: GOR, Bo at bubble point, stock-tank oil density and API."""
        r = engine.separator_test(self._spec(fluid_handle), self._stages(stages))
        return {"ok": True, **r, "spoken_summary": f"GOR {r['gor_sm3_sm3']:.0f} standard cubic metres per cubic metre, "
                                                    f"Bo at bubble point {r['bo_at_pb']:.3f}, API {r['api']:.0f}."}

    def simulate_cce(self, fluid_handle: str, pressures: list[float]) -> dict:
        """Constant composition expansion at reservoir temperature: relative volume and Y-function."""
        rows = engine.simulate_cce(self._spec(fluid_handle), pressures)
        return {"ok": True, "rows": rows, "spoken_summary": f"CCE simulated at {len(rows)} pressures."}

    def simulate_dl(self, fluid_handle: str, pressures: list[float]) -> dict:
        """Differential liberation at reservoir temperature: Rs_D, Bo_D, oil density."""
        rows = engine.simulate_dl(self._spec(fluid_handle), pressures)
        return {"ok": True, "rows": rows, "spoken_summary": f"DL simulated at {len(rows)} steps."}

    def simulate_viscosity(self, fluid_handle: str, pressures: list[float]) -> dict:
        """Oil and gas viscosity of the reservoir fluid at reservoir temperature."""
        rows = engine.simulate_viscosity(self._spec(fluid_handle), pressures)
        return {"ok": True, "rows": rows, "spoken_summary": f"Viscosity at {len(rows)} pressures."}

    def tune(self, fluid_handle: str, psat_lab: float, lab_dl: list[dict] | None = None,
             lab_viscosity: list[dict] | None = None, regress_dl: bool = True, measured_gor: float | None = None,
             measured_bo: float | None = None, stages: list[dict] | None = None, recombine: bool = True) -> dict:
        """Tune the EOS to the lab saturation pressure (the C1 / plus-fraction interaction coefficient), then check
        Bo, Rs and viscosity against the lab DL and viscosity data and the configured tolerances. If Bo or Rs misses,
        the EOS is regressed to the DL and Psat together (bo_rs_tuning: kij, the plus fraction's molar mass, the
        pseudo-components' Tc and Pc) and checked again; then, if the oil viscosity misses, LBC's coefficients are
        regressed to the lab viscosity (viscosity_tuning). What still misses needs the user's decision.
        regress_dl=False: Bo and Rs are only checked (the EOS as characterised and tuned to Psat).
        With no DL, a measured separator GOR and Bo at Pb (the lab report's Info sheet; stages, the separator train) are
        tuning targets (#231): if the GOR misses, the light ends (N2 to C6) are recombined with the oil until it
        matches (summary_tuning.recombination; recombine=False: not); if the GOR or Bo still misses, the EOS is
        regressed to Psat, GOR and Bo together (summary_tuning.regression; regress_dl=False: not)."""
        spec = self._spec(fluid_handle)
        try:
            tuned, psat_report = engine.tune_psat(spec, float(psat_lab))
        except ValueError as e:
            raise ToolError(INVALID_INPUT, str(e)) from e
        tol = dict(self.cfg.tolerances) if self.cfg else {"psat": 0.02, "bo": 0.02, "rs": 0.03, "mu_o": 0.10}
        checks = {"psat": {"error": psat_report["psat_error_after"], "tolerance": tol["psat"]}}
        bo_rs_tuning = None
        dl_rows = None
        if lab_dl:
            def dl_checks(spec) -> tuple[dict, list[dict]]:
                rows = engine.compare_dl(spec, lab_dl)
                out = {}
                for k in ("bo", "rs"):
                    errs = [r[k] for r in rows if r[k] is not None]
                    if errs:
                        out[k] = {"error": max(errs, key=abs), "tolerance": tol[k]}
                return out, rows
            dl, dl_rows = dl_checks(tuned)
            if regress_dl and any(abs(c["error"]) > c["tolerance"] for c in dl.values()):
                try:
                    regressed, bo_rs_tuning = engine.regress_bo_rs(tuned, float(psat_lab), lab_dl, tolerances=tol)
                except ValueError:                 # Psat out of reach with the regressed fluid: keep the Psat tuning
                    regressed = None
                if regressed is not None:
                    tuned = regressed
                    psat_after = engine.saturation_pressure(tuned)
                    checks["psat"]["error"] = (psat_after - float(psat_lab)) / float(psat_lab)
                    psat_report = {**psat_report, "psat_after": psat_after,
                                   "psat_error_after": checks["psat"]["error"], "after": tuned.kij_c1_plus}
                    dl, dl_rows = dl_checks(tuned)
            checks.update(dl)
        summary_tuning = None
        summary_stages = None
        if not lab_dl and (measured_gor or measured_bo):
            summary_stages = self._stages(stages)
            tuned, psat_report, summary_tuning = self._tune_summary(
                tuned, psat_report, float(psat_lab), measured_gor, measured_bo, summary_stages, tol,
                recombine=recombine, regress=regress_dl)
            e = summary_tuning["errors"]
            checks["psat"]["error"] = e["psat"]
            if measured_gor:
                checks["gor"] = {"error": e["gor"], "tolerance": tol.get("gor", tol["rs"])}
            if measured_bo:
                checks["bo_fb"] = {"error": e["bo_fb"], "tolerance": tol["bo"]}
        viscosity_tuning = None
        viscosity_rows = None
        if lab_viscosity:
            def mu_error(spec):
                model = engine.simulate_viscosity(spec, [v["pressure"] for v in lab_viscosity])
                errs = [(m["mu_o"] - v["mu_o"]) / v["mu_o"] for m, v in zip(model, lab_viscosity)
                        if m["mu_o"] and v.get("mu_o")]
                return (max(errs, key=abs) if errs else None), model
            err, viscosity_rows = mu_error(tuned)
            if err is not None and abs(err) > tol["mu_o"] and sum(1 for v in lab_viscosity if v.get("mu_o")) >= 5:
                tuned, viscosity_tuning = engine.tune_viscosity(tuned, lab_viscosity)
                err, viscosity_rows = mu_error(tuned)
            if err is not None:
                checks["mu_o"] = {"error": err, "tolerance": tol["mu_o"]}
        for c in checks.values():
            c["passed"] = abs(c["error"]) <= c["tolerance"]
        failed = [k for k, c in checks.items() if not c["passed"]]
        h = self._store(tuned)
        say = ("All matches within tolerance." if not failed else
               "Outside tolerance: " + ", ".join(f"{k} {checks[k]['error']*100:+.1f} percent" for k in failed) + ".")
        tuned_dl = ""
        if bo_rs_tuning:
            b, a = bo_rs_tuning["max_error_before"], bo_rs_tuning["max_error_after"]
            tuned_dl = (" Regressed the fluid to the DL: Bo " + f"{b['bo']*100:+.1f} to {a['bo']*100:+.1f} percent, "
                        f"Rs {b['rs']*100:+.1f} to {a['rs']*100:+.1f} percent.")
        tuned_mu = (f" Regressed the oil viscosity model (LBC) to {viscosity_tuning['points']} lab points: "
                    f"{viscosity_tuning['max_error_before']*100:+.0f} percent before, "
                    f"{viscosity_tuning['max_error_after']*100:+.1f} percent after." if viscosity_tuning else "")
        tuned_summary = ""
        if summary_tuning:
            rc, rg = summary_tuning.get("recombination"), summary_tuning.get("regression")
            if rc and rc.get("light_ends_factor"):
                tuned_summary += (f" Recombined the gas with the oil to the measured GOR: light ends times "
                                  f"{rc['light_ends_factor']:.2f}, GOR {rc['gor_before']:.0f} to {rc['gor_after']:.0f}.")
            elif rc:
                tuned_summary += f" Not recombined: {rc['reason']}"
            if rg and rg.get("kept", True):
                tuned_summary += " Regressed the fluid to Psat, GOR and Bo."
        k = tuned.kij_c1_plus
        kij_say = (f" The C1-C7+ interaction coefficient is {k:+.3f}, outside the usual plus or minus "
                   f"{engine.KIJ_USUAL:.2f}: the composition may not fit this fluid." if k is not None
                   and abs(k) > engine.KIJ_USUAL else "")
        evidence = tuning_evidence.capture(
            psat_lab=float(psat_lab), lab_dl=lab_dl, lab_viscosity=lab_viscosity,
            measured_gor=measured_gor, measured_bo=measured_bo,
            summary_stages=[{"pressure": s.pressure, "temperature": s.temperature}
                            for s in summary_stages] if summary_stages is not None else None,
            stage_source=("explicit" if stages else "default") if summary_stages is not None else "not_used",
            tolerances=tol, checks=checks, regress_dl=regress_dl, recombine=recombine,
            comparison_capture=tuning_pairs.capture_pairs(
                lab_dl=lab_dl, dl_rows=dl_rows, lab_viscosity=lab_viscosity, viscosity_rows=viscosity_rows,
                psat_model=psat_report["psat_after"],
                summary_model=summary_tuning["errors"]["model"] if summary_tuning else None, checks=checks,
            ),
        )
        return {"ok": True, "fluid_handle": h, "spec": tuned.to_dict(), "psat_tuning": psat_report,
                "tuning_evidence": evidence,
                "bo_rs_tuning": bo_rs_tuning, "summary_tuning": summary_tuning,
                "viscosity_tuning": viscosity_tuning, "checks": checks,
                "within_tolerance": not failed,
                "note": "Psat is tuned, Bo and Rs regressed when they miss, the oil viscosity likewise; a miss left "
                        "needs your decision.",
                "spoken_summary": f"Tuned saturation pressure to {psat_report['psat_after']:.0f} bar."
                                  f"{tuned_dl}{tuned_summary}{tuned_mu} {say}{kij_say}"}

    @staticmethod
    def _tune_summary(tuned, psat_report, psat_lab, gor, bo, stages, tol, recombine=True, regress=True):
        """Psat, GOR and Bo at Pb without a DL (#231): recombination to the GOR, then a regression if one still
        misses. Returns the fluid, its Psat report and {recombination, regression, errors}."""
        tol_gor = tol.get("gor", tol["rs"])
        out = {"recombination": None, "regression": None}
        e = engine.summary_errors(tuned, psat_lab, gor, bo, stages)
        out["before"] = e["model"]

        def misses(e):
            return ((e["gor"] is not None and abs(e["gor"]) > tol_gor)
                    or (e["bo_fb"] is not None and abs(e["bo_fb"]) > tol["bo"]))
        if gor and abs(e["gor"]) > tol_gor and recombine:
            try:
                tuned, out["recombination"] = engine.recombine_to_gor(tuned, psat_lab, float(gor), stages, tol=tol_gor)
            except ValueError as x:
                out["recombination"] = {"light_ends_factor": None, "reason": str(x)}
            e = engine.summary_errors(tuned, psat_lab, gor, bo, stages)
        if regress and misses(e):
            regressed, out["regression"] = engine.regress_summary(tuned, psat_lab, gor, bo, stages, tolerances=tol)
            e2 = engine.summary_errors(regressed, psat_lab, gor, bo, stages)
            worst = lambda e: max(abs(v) for v in (e["gor"], e["bo_fb"]) if v is not None)  # noqa: E731
            if worst(e2) < worst(e) and abs(e2["psat"]) <= tol["psat"]:
                tuned, e = regressed, e2
            else:
                out["regression"]["kept"] = False
        out["errors"] = e
        out["after"] = e["model"]
        psat_report = {**psat_report, "psat_after": e["model"]["psat"], "psat_error_after": e["psat"],
                       "after": tuned.kij_c1_plus}
        return tuned, psat_report, out

    def generate_black_oil(self, fluid_handle: str, p_min: float, p_max: float, n: int = 12,
                           stages: list[dict] | None = None, salinity_ppm: float = 0.0) -> dict:
        """Generate OPM black-oil tables (PVTO, PVDG, PVTW, DENSITY) in the data server's row format."""
        try:
            r = engine.generate_black_oil(self._spec(fluid_handle), float(p_min), float(p_max), n=int(n),
                                          stages=self._stages(stages), salinity_ppm=float(salinity_ppm))
        except ValueError as e:
            raise ToolError(INVALID_INPUT, str(e)) from e
        s = r["summary"]
        return {"ok": True, **r, "spoken_summary": f"Black-oil tables ready: bubble point {s['psat_bar']:.0f} bar, "
                                                    f"Rs {s['rs_at_pb']:.0f}, Bo {s['bo_at_pb']:.3f}."}


TOOLS = ["characterize", "saturation_pressure", "simulate_separator", "simulate_cce", "simulate_dl",
         "simulate_viscosity", "tune", "generate_black_oil"]


def wrap(svc: PVTService, name: str):
    fn = getattr(svc, name)

    @functools.wraps(fn)
    def tool(**kwargs):
        with svc.lock:
            try:
                return fn(**kwargs)
            except ToolError as e:
                return e.to_dict()
            except Exception as e:  # noqa: BLE001  (NeqSim/Java failures)
                return ToolError("ENGINE_ERROR", f"{type(e).__name__}: {e}").to_dict()

    return tool


def build_server(cfg: cfgmod.Config | None) -> tuple[MCPServer, PVTService]:
    svc = PVTService(cfg)
    server = MCPServer("arsnt-pvt", instructions=(
        "NeqSim PVT engine. Characterize a fluid, simulate lab tests, tune, then generate black-oil tables "
        "and pass them to the data server's write_tables. METRIC units."))
    for name in TOOLS:
        server.add_tool(wrap(svc, name), name=name, description=getattr(PVTService, name).__doc__)
    return server, svc


def main(argv=None):
    p = argparse.ArgumentParser(prog="arsnt-pvt")
    p.add_argument("--config")
    a = p.parse_args(argv)
    cfg = None
    try:
        cfg = cfgmod.load(a.config)
    except FileNotFoundError:
        pass
    server, _ = build_server(cfg)
    server.run("stdio")


if __name__ == "__main__":
    main()
