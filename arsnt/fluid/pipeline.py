"""Fluid modeler pipeline: lab data -> tuned EOS -> black-oil tables -> draft -> QC report -> review.

The QC report is the executed standard notebook (arsnt/notebooks/fluid_qc.ipynb) exported to HTML,
or the static HTML report when [qc] report = "html".

The agent drives this through `arsnt fluid build` (or step by step through the MCP tools).
It uses the same DataService (fluid profile) and PVTService as the MCP servers, so every rule applies.
"""
from __future__ import annotations

from pathlib import Path

from ..core.errors import INVALID_INPUT, ToolError
from ..core.models import review_state
from ..notebooks import runner
from ..pvt.defaults import DEFAULT_STAGES
from ..pvt.engine import KIJ_USUAL
from ..reports.fluid_report import build_report
from ..servers.data_server import DataService
from ..servers.data_server import wrap as dwrap
from ..servers.pvt_server import PVTService
from ..servers.pvt_server import wrap as pwrap


def _ok(r: dict) -> dict:
    if not r.get("ok"):
        raise ToolError(r.get("code", "ERROR"), r.get("message", "step failed"), r.get("details"))
    return r


def _dense(lab_ps: list[float], lo: float, hi: float, n: int = 15) -> list[float]:
    grid = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    return sorted(set(round(p, 3) for p in grid + list(lab_ps)), reverse=True)


def build_fluid_model(fi: dict, model_name: str, *, data: DataService, pvt: PVTService, options: dict | None = None,
                      origin: str = "built", user_description: str | None = None, allow_default_stages: bool = False,
                      accept_tolerance_miss: bool = False, gaps: list[dict] | None = None, n: int = 12,
                      inline_js: bool = True) -> dict:
    options = dict(options or {})
    regress_dl = options.pop("eos_regression", True)      # False: Bo and Rs checked, the EOS not regressed to them
    recombine = options.pop("recombination", True)        # False: no DL, the GOR checked, the gas not recombined
    gaps = gaps or []
    required = [g for g in gaps if g["severity"] == "required" and not (allow_default_stages and g["item"] == "separator")]
    if required:
        raise ToolError(INVALID_INPUT, "required lab data is missing", required)
    D = lambda name, **kw: _ok(dwrap(data, name)(**kw))  # noqa: E731
    P = lambda name, **kw: _ok(pwrap(pvt, name)(**kw))  # noqa: E731
    assumptions = [f"{g['item']}: {g['message']}" for g in gaps if g["severity"] == "recommended"]

    stages = fi.get("separator_stages") or None
    if not stages:
        assumptions.append("separator: field stages not given; default 2-stage separator (30 bar/40 degC, then stock tank)")

    # 1. characterise and tune
    ch = P("characterize", composition=fi["composition"], plus_fraction=fi["plus_fraction"],
           scn_fractions=fi.get("scn_fractions") or None, temperature_c=fi["temperature_c"],
           **{k: v for k, v in options.items() if v is not None})
    for g in ch.get("generalized") or []:  # also listed by the reader's gaps; here when they didn't come through
        if f"composition: {g}" not in assumptions:
            assumptions.append(f"composition: {g}")
    tuned = P("tune", fluid_handle=ch["fluid_handle"], psat_lab=fi["psat_lab"],
              lab_dl=fi.get("dl") or None, lab_viscosity=fi.get("viscosity") or None, regress_dl=regress_dl,
              measured_gor=(fi.get("measured") or {}).get("measured_gor_sm3_sm3"),
              measured_bo=(fi.get("measured") or {}).get("measured_bo_fb"), stages=fi.get("separator_stages") or None,
              recombine=recombine)
    h = tuned["fluid_handle"]
    if fi.get("dl"):
        assumptions.append("DL Rs: the gas liberated at each stage counted as PVT labs do, every mole as ideal gas at "
                           "standard conditions (liquid dropout included); the PVTO Rs is the separator train's gas")
    bt = tuned.get("bo_rs_tuning")
    if bt:
        label = {"kij_c1_plus": "C1-plus kij", "plus_mw_multiplier": "plus fraction molar mass x",
                 "pseudo_tc_multiplier": "pseudo-component Tc x", "pseudo_pc_multiplier": "pseudo-component Pc x"}
        b, a = bt["max_error_before"], bt["max_error_after"]
        assumptions.append(
            f"EOS regressed to the DL ({bt['points']} points) and Psat: "
            + ", ".join(f"{label[k]} {v['before']:.4f} -> {v['after']:.4f}" if k == "kij_c1_plus" else
                        f"{label[k]} {v['before']:.3f} -> {v['after']:.3f}" for k, v in bt["parameters"].items())
            + f"; Bo {b['bo']*100:+.1f}% -> {a['bo']*100:+.1f}%, Rs {b['rs']*100:+.1f}% -> {a['rs']*100:+.1f}%"
            + (f"; at a bound: {', '.join(label[k].rstrip(' x') for k in bt['at_bound'])}" if bt["at_bound"] else ""))
    st = tuned.get("summary_tuning")
    if st:
        rc, rg = st.get("recombination"), st.get("regression")
        targets = " and ".join(k for k, c in (("GOR", "gor"), ("Bo at Pb", "bo_fb")) if c in tuned["checks"])
        assumptions.append(f"no DL: the EOS tuned to the measured Psat and separator {targets} (lab report Info sheet)")
        if rc and rc.get("light_ends_factor"):
            assumptions.append(
                f"composition recombined to the measured GOR: the light ends (N2 to C6) x{rc['light_ends_factor']:.3f} "
                f"against the same oil ({rc['light_ends_mol_pct_before']:.1f} -> {rc['light_ends_mol_pct_after']:.1f} "
                f"mol %), GOR {rc['gor_before']:.1f} -> {rc['gor_after']:.1f} sm3/sm3 (measured {rc['gor_measured']:.1f})")
        elif rc:
            assumptions.append(f"composition not recombined: {rc['reason']}")
        if rg and rg.get("kept", True):
            label = {"kij_c1_plus": "C1-plus kij", "plus_mw_multiplier": "plus fraction molar mass x",
                     "pseudo_tc_multiplier": "pseudo-component Tc x", "pseudo_pc_multiplier": "pseudo-component Pc x"}
            assumptions.append(
                "EOS regressed to Psat, GOR and Bo: " + ", ".join(
                    f"{label[k]} {v['before']:.4f} -> {v['after']:.4f}" if k == "kij_c1_plus" else
                    f"{label[k]} {v['before']:.3f} -> {v['after']:.3f}" for k, v in rg["parameters"].items())
                + (f"; at a bound: {', '.join(label[k].rstrip(' x') for k in rg['at_bound'])}" if rg["at_bound"] else ""))
    k = tuned["spec"].get("kij_c1_plus")
    if k is not None and abs(k) > KIJ_USUAL:
        assumptions.append(f"C1-C7+ interaction coefficient {k:+.3f} to reach Psat, outside the usual +-{KIJ_USUAL:.2f}: "
                           f"the composition may not fit this fluid")
    vt = tuned.get("viscosity_tuning")
    if vt:
        assumptions.append(f"viscosity: oil viscosity by LBC, its five coefficients regressed to the {vt['points']} lab "
                           f"points (max error {vt['max_error_before']*100:+.1f}% with NeqSim's default model, "
                           f"{vt['max_error_after']*100:+.1f}% after): {', '.join(f'{x:.6g}' for x in vt['lbc_parameters'])}; "
                           f"gas viscosity: NeqSim's default")
    if not tuned["within_tolerance"] and not accept_tolerance_miss:
        return {"ok": False, "status": "needs_decision", "checks": tuned["checks"], "psat_tuning": tuned["psat_tuning"],
                **({"tuning_evidence": tuned["tuning_evidence"]} if "tuning_evidence" in tuned else {}),
                "spoken_summary": tuned["spoken_summary"] + " I stopped before writing the model; tell me to accept "
                "the miss, change EOS options, or check the lab data."}
    if not tuned["within_tolerance"]:
        assumptions.append("tolerance miss accepted by the user: " +
                           ", ".join(f"{k} {c['error']*100:+.1f}%" for k, c in tuned["checks"].items() if not c["passed"]))

    # 2. simulations for QC
    psat = tuned["psat_tuning"]["psat_after"]
    p_min = fi.get("p_min") or round(0.1 * psat, 1)
    p_max = fi.get("p_max") or round(3 * psat, 1)
    qc_sim = {
        "cce": P("simulate_cce", fluid_handle=h, pressures=_dense([r["pressure"] for r in fi.get("cce", [])], p_min, p_max))["rows"],
        "dl": P("simulate_dl", fluid_handle=h, pressures=_dense([r["pressure"] for r in fi.get("dl", [])], p_min, psat * 0.98))["rows"],
        "viscosity": P("simulate_viscosity", fluid_handle=h, pressures=_dense([r["pressure"] for r in fi.get("viscosity", [])], p_min, p_max))["rows"],
    }
    sep = P("simulate_separator", fluid_handle=h, stages=stages)

    # 3. black-oil tables
    bo = P("generate_black_oil", fluid_handle=h, p_min=p_min, p_max=p_max, n=n, stages=stages,
           salinity_ppm=fi.get("salinity_ppm") or 0.0)   # blank: fresh water, a gap
    assumptions += bo["summary"]["assumptions"]
    if not fi.get("rsvd"):
        rs_pb = max(r["rs"] for r in bo["tables"]["pvto"] if r["is_saturated"])  # exactly the table value
        bo["tables"]["rsvd"] = [{"eqlnum": 1, "depth": 0.0, "rs": rs_pb},
                                {"eqlnum": 1, "depth": 10000.0, "rs": rs_pb}]
        assumptions.append(f"RSVD: no depth data; constant initial Rs = Rs at bubble point ({rs_pb:.1f} sm3/sm3)")

    # 4. draft version
    src = [D("register_file", path=fi["source_file"], kind="lab_report")["file_id"]] if fi.get("source_file") else []
    v = D("create_version", kind="fluid", model_name=model_name, origin=origin, source_file_ids=src, header={
        "unit_system": "METRIC", "phases": "OIL,WATER,GAS", "model_type": "black_oil", "has_disgas": 1, "has_vapoil": 0,
        "user_description": user_description,
        "spec_json": {"fluid_spec": tuned["spec"], "psat_tuning": tuned["psat_tuning"], "checks": tuned["checks"],
                      **({"tuning_evidence": tuned["tuning_evidence"]} if "tuning_evidence" in tuned else {}),
                      "separator_stages": stages, "p_range": [p_min, p_max], "sample": fi.get("sample_name")},
        "assumptions_json": assumptions})
    vid = v["version_id"]
    for table, rows in bo["tables"].items():
        D("write_tables", kind="fluid", version_id=vid, table=table, rows=rows, replace=True)
    val = D("run_validator", kind="fluid", version_id=vid)
    if not val["passed"]:
        return {"ok": False, "status": "draft", "version_id": vid, "validator": val,
                "spoken_summary": val["spoken_summary"] + " The draft is kept for fixing."}

    # 5. QC report and submission
    m = fi.get("measured", {})
    metrics = {"psat_lab": fi["psat_lab"], "psat_model": psat,
               "psat_error_pct": tuned["psat_tuning"]["psat_error_after"] * 100,
               "rs_at_pb": bo["summary"]["rs_at_pb"], "bo_at_pb": bo["summary"]["bo_at_pb"],
               "gor_model": sep["gor_sm3_sm3"], "gor_measured": m.get("measured_gor_sm3_sm3"),
               "api_model": sep["api"], "api_measured": m.get("measured_api")}
    for k, c in tuned["checks"].items():
        if k != "psat":
            metrics[f"{k}_max_error_pct"] = round(c["error"] * 100, 2)
    lab = {"cce": fi.get("cce", []), "dl": fi.get("dl", []), "viscosity": fi.get("viscosity", [])}
    qc_extra, findings_say = {}, ""
    if data.cfg.qc_report == "notebook":
        folder = runner.qc_dir(data.cfg.file_store, model_name, v["version"], version_id=vid)
        runner.write_payload(folder, {
            "model_name": model_name, "version": v["version"], "version_id": vid, "sample": fi.get("sample_name"),
            "db_path": str(data.cfg.database), "spec": tuned["spec"], "metrics": metrics, "checks": tuned["checks"],
            **({"tuning_evidence": tuned["tuning_evidence"]} if "tuning_evidence" in tuned else {}),
            "assumptions": assumptions, "validator_warnings": val["warnings"], "p_range": [p_min, p_max],
            "lab": {**lab, "composition": fi["composition"], "plus_fraction": fi["plus_fraction"],
                    "scn_fractions": fi.get("scn_fractions") or [],
                    "separator_stages": stages or [{"pressure": s.pressure, "temperature": s.temperature}
                                                   for s in DEFAULT_STAGES], "measured": m},
            "model": {**qc_sim, "separator": sep,
                      # DL is path dependent: compare point by point on the lab's own steps
                      "dl_lab_steps": P("simulate_dl", fluid_handle=h,
                                        pressures=[r["pressure"] for r in fi["dl"]])["rows"] if fi.get("dl") else []}})
        nb = runner.run_fluid_qc(folder, data.cfg.database, vid, timeout=data.cfg.qc_timeout_s)
        if not nb["ok"]:
            return {"ok": False, "status": "draft", "version_id": vid, "qc_notebook": nb["notebook"],
                    "error": nb["error"], "spoken_summary": f"The QC notebook failed ({nb['error']}). The draft is "
                    f"kept; open {nb['notebook']} to see the failing cell."}
        report = Path(nb["html"])
        D("register_file", path=nb["notebook"], kind="qc_report", note=f"executed QC notebook, fluid version {vid}")
        D("register_file", path=nb["payload"], kind="qc_report", note=f"QC payload, fluid version {vid}")
        s = nb["summary"]
        qc_extra = {"qc_notebook": nb["notebook"], "qc_findings": s["counts"], "qc_overall": s["overall"],
                    "qc_notebook_sha256": nb["notebook_sha256"]}
        if s["overall"] != "pass":
            findings_say = (f" The QC notebook flags {s['counts']['fail']} fail and {s['counts']['warn']} warn "
                            f"finding(s) for the reviewer.")
    else:
        report = build_report(runner.qc_report_path(data.cfg.file_store, "fluid", model_name, v["version"], vid), model_name=model_name,
                              version=v["version"], sample=fi.get("sample_name"), metrics=metrics, checks=tuned["checks"],
                              assumptions=assumptions, warnings=val["warnings"], tables=bo["tables"], qc_sim=qc_sim,
                              lab=lab, spec=tuned["spec"], inline_js=inline_js)
    rid = D("register_file", path=str(report), kind="qc_report")["file_id"]
    sub = D("submit_for_review", kind="fluid", version_id=vid, qc_report_file_id=rid,
            metrics={**{k: (round(x, 4) if isinstance(x, float) else x) for k, x in metrics.items()},
                     **{k: x for k, x in qc_extra.items() if k != "qc_notebook"}})
    qc_notice = sub.get("structured_qc", {}).get("message", "")
    return {"ok": True, "status": sub["header"]["status"], "version_id": vid, "version": v["version"],
            "qc_report": str(report), **({"structured_qc": sub["structured_qc"]} if "structured_qc" in sub else {}), **qc_extra, "metrics": metrics, "checks": tuned["checks"],
            "assumptions": assumptions,
            **({"tuning_evidence": tuned["tuning_evidence"]} if "tuning_evidence" in tuned else {}),
            "spoken_summary": (f"Fluid {model_name} version {v['version']} {review_state(sub)}. Bubble point "
                               f"{psat:.0f} bar, Rs {metrics['rs_at_pb']:.0f}, Bo {metrics['bo_at_pb']:.3f}; "
                               f"all checks within tolerance." if tuned["within_tolerance"] else
                               f"Fluid {model_name} version {v['version']} {review_state(sub)}, with an accepted "
                               f"tolerance miss.") + findings_say + (" " + qc_notice if qc_notice else "")}
