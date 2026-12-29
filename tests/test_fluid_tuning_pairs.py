"""D4 exact final comparator coverage (pure synthetic tests, no EOS rerun)."""
from copy import deepcopy
import unittest

from arsnt.pvt import tuning_evidence as ev, tuning_pairs as pairs


def check(error, tolerance=.02):
    return {"error": error, "tolerance": tolerance, "passed": abs(error) <= tolerance}


def capture(dl=None, viscosity=None, checked=None, raw=None, **kwargs):
    args = dict(psat_lab=100., lab_dl=dl, lab_viscosity=viscosity,
                measured_gor=None, measured_bo=None, summary_stages=None,
                stage_source="not_used", tolerances={"psat": .02, "bo": .02, "rs": .03, "mu_o": .10},
                checks=checked if checked is not None else {"psat": check(0.)},
                regress_dl=False, recombine=False, comparison_capture=raw)
    return ev.capture(**{**args, **kwargs})


def coverage(record):
    return {c["check"]: c for c in record["pair_coverage"]["checks"]}


def dl_row(lab, pressure, bo_model, rs_model):
    """Shape and exact selected operands of engine.compare_dl (synthetic)."""
    return {"lab": lab, "model": {"pressure": pressure, "bo_d": bo_model, "rs_d": rs_model},
            "bo": (bo_model - lab["bo"]) / lab["bo"] if lab.get("bo") else None,
            "rs": (rs_model - lab["rs"]) / lab["rs"] if (lab.get("rs") or 0) > 0 else None}


class TuningPairTests(unittest.TestCase):
    def test_complete_dl_and_actual_saturated_fallback_zero_rs_excluded(self):
        dl = [{"pressure": 101., "bo": 1., "rs": 10.},
              {"pressure": 50., "bo": 1., "rs": 0.}]
        rows = [dl_row(dl[0], 100., 1.25, 10.), dl_row(dl[1], 50., 1., 0.)]
        checks = {"psat": check(0.), "bo": check(.25), "rs": check(0., .03)}
        raw = pairs.capture_pairs(lab_dl=dl, dl_rows=rows, lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model=None, checks=checks)
        record = capture(dl=dl, checked=checks, raw=raw)
        c = coverage(record)
        self.assertEqual(record["schema"], ev.SCHEMA_V2)
        self.assertEqual(c["bo"]["state"], "complete_positive_targets")
        self.assertEqual(c["bo"]["basis_counts"]["at_saturation_fallback"], 1)
        self.assertEqual(c["bo"]["legacy_aggregate"], "consistent")
        self.assertEqual(c["rs"]["paired_positive_count"], 1)
        self.assertEqual(c["rs"]["actual_pair_count"], 1)
        self.assertEqual(c["gor"]["state"], "not_applicable")
        self.assertEqual(c["bo_fb"]["state"], "not_applicable")
        self.assertEqual(c["mu_o"]["state"], "not_applicable")
        self.assertEqual(c["psat"]["state"], "complete_positive_targets")
        self.assertEqual(record["engineering_acceptance"], "not_evaluated")
        self.assertIn("pair_completeness", record["not_evaluated"])
        self.assertEqual(next(o for o in record["observations"] if o["check"] == "bo")["comparison_result"], "fail")
        self.assertEqual(ev.read_pair_coverage({"checks": checks, "tuning_evidence": record}), record["pair_coverage"])

    def test_partial_pair_population_even_when_reported_check_passes(self):
        dl = [{"pressure": 100., "bo": 1., "rs": 10.},
              {"pressure": 50., "bo": 1., "rs": 10.}]
        checks = {"psat": check(0.), "bo": check(0.), "rs": check(0., .03)}
        raw = pairs.capture_pairs(lab_dl=dl, dl_rows=[dl_row(dl[0], 100., 1., 10.)],
                                  lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model=None, checks=checks)
        c = coverage(capture(dl=dl, checked=checks, raw=raw))
        self.assertEqual(c["bo"]["state"], "partial_positive_targets")
        self.assertEqual(c["bo"]["unpaired_positive_indices"], [1])
        self.assertEqual(c["bo"]["legacy_aggregate"], "consistent")

    def test_viscosity_ordered_zip_retains_missing_target_and_signed_tie(self):
        viscosity = [{"pressure": 100., "mu_o": 2.}, {"pressure": 90., "mu_o": 2.},
                     {"pressure": 80., "mu_o": None}, {"pressure": 70., "mu_o": 2.}]
        model = [{"pressure": 100., "mu_o": 1.5}, {"pressure": 90., "mu_o": 2.5},
                 {"pressure": 80., "mu_o": 3.}]
        checks = {"psat": check(0.), "mu_o": check(-.25, .1)}
        raw = pairs.capture_pairs(lab_dl=None, dl_rows=None, lab_viscosity=viscosity,
                                  viscosity_rows=model, psat_model=100., summary_model=None, checks=checks)
        record = capture(viscosity=viscosity, checked=checks, raw=raw)
        c = coverage(record)["mu_o"]
        self.assertEqual(c["state"], "partial_positive_targets")
        self.assertEqual(c["legacy_aggregate"], "consistent")  # first tied error, signed
        self.assertEqual(c["unpaired_positive_indices"], [3])
        self.assertEqual(next(o for o in record["observations"] if o["check"] == "mu_o")
                         ["input_counts"]["missing_targets"], 1)

    def test_pair_pressure_error_duplicate_and_legacy_max_refused(self):
        dl = [{"pressure": 80., "bo": 1., "rs": 10.}]
        checks = {"psat": check(0.), "bo": check(0.), "rs": check(0., .03)}
        raw = pairs.capture_pairs(lab_dl=dl, dl_rows=[dl_row(dl[0], 80., 1., 10.)],
                                  lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model=None, checks=checks)
        for field, value, reason in [
                ("model_pressure", 101., "comparison_pressure_basis_mismatch"),
                ("model_value", 1.05, "relative_error_mismatch"),
                ("lab_index", True, "invalid_duplicate_or_out_of_order_lab_index")]:
            with self.subTest(field=field):
                altered = deepcopy(raw)
                altered["series"]["bo"][0][field] = value
                c = coverage(capture(dl=dl, checked=checks, raw=altered))["bo"]
                self.assertEqual(c["state"], "inconsistent")
                self.assertIn(reason, c["issues"])
        altered = deepcopy(raw)
        altered["series"]["bo"].append(dict(altered["series"]["bo"][0]))
        self.assertIn("invalid_duplicate_or_out_of_order_lab_index",
                      coverage(capture(dl=dl, checked=checks, raw=altered))["bo"]["issues"])
        wrong = dict(checks, bo=check(.01))
        self.assertEqual(coverage(capture(dl=dl, checked=wrong, raw=raw))["bo"]["legacy_aggregate"], "mismatch")

    def test_summary_actual_scalar_values_and_explicit_or_default_stage_basis(self):
        stages = [{"pressure": 30., "temperature": 40.}]
        checks = {"psat": check(0.), "gor": check(.25, .03)}
        raw = pairs.capture_pairs(lab_dl=None, dl_rows=None, lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model={"gor": 125.}, checks=checks)
        for source in ("explicit", "default"):
            record = capture(checked=checks, raw=raw, measured_gor=100.,
                             summary_stages=stages, stage_source=source)
            c = coverage(record)
            self.assertEqual(c["gor"]["state"], "complete_positive_targets")
            self.assertEqual(c["bo_fb"]["state"], "not_applicable")
            self.assertEqual(c["bo"]["state"], "not_applicable")
            saved = {"checks": checks, "tuning_evidence": record,
                     "separator_stages": stages if source == "explicit" else None}
            self.assertEqual(ev.read_stored(saved), record)
            saved["separator_stages"] = [{"pressure": 20., "temperature": 30.}]
            self.assertEqual(ev.read_stored(saved)["reason"], "invalid_or_inconsistent_capture")
        c = coverage(capture(checked=checks, raw=raw, measured_gor=100.))["gor"]
        self.assertEqual(c["reason"], "summary_separator_basis_unavailable")

    def test_no_pair_and_invalid_target_are_not_optional(self):
        viscosity = [{"pressure": 50., "mu_o": 0.}, {"pressure": 30., "mu_o": None}]
        checks = {"psat": check(0.)}
        raw = pairs.capture_pairs(lab_dl=None, dl_rows=None, lab_viscosity=viscosity,
                                  viscosity_rows=[{"pressure": 50., "mu_o": 1.}],
                                  psat_model=100., summary_model=None, checks=checks)
        c = coverage(capture(viscosity=viscosity, checked=checks, raw=raw))["mu_o"]
        self.assertEqual(c["state"], "no_positive_targets")
        c = coverage(capture(viscosity=[{"pressure": 50., "mu_o": 2.}], checked=checks, raw=raw))["mu_o"]
        self.assertEqual(c["state"], "no_positive_pairs")

    def test_unavailable_and_historical_not_backfilled(self):
        checks = {"psat": check(0.)}
        lab = [{"pressure": 100., "bo": 1., "rs": 10.}]
        copied_row = dl_row(dict(lab[0]), 100., 1., 10.)
        raw = pairs.capture_pairs(lab_dl=lab, dl_rows=[copied_row], lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model=None, checks=checks)
        self.assertEqual(raw["state"], "unavailable")  # cannot link original row identity
        v2 = capture(dl=lab, checked=checks, raw=raw)
        self.assertEqual(ev.read_pair_coverage({"checks": checks, "tuning_evidence": v2})["state"], "unavailable")
        v1 = capture(checked=checks)
        self.assertEqual(ev.read_stored({"checks": checks, "tuning_evidence": v1}), v1)
        self.assertEqual(ev.read_pair_coverage({"checks": checks, "tuning_evidence": v1})["reason"],
                         "historical_tune_time_pair_capture_missing")
        self.assertEqual(ev.read_pair_coverage({})["reason"], "tune_time_capture_missing")

    def test_replay_rejects_rehashed_forged_results_and_stored_check_drift(self):
        checks = {"psat": check(0.)}
        raw = pairs.capture_pairs(lab_dl=None, dl_rows=None, lab_viscosity=None, viscosity_rows=None,
                                  psat_model=100., summary_model=None, checks=checks)
        for record in (capture(checked=checks), capture(checked=checks, raw=raw)):
            altered = deepcopy(record)
            altered["observations"][0]["applicable_target"] = False
            altered["sha256"] = ev._digest({k: v for k, v in altered.items() if k != "sha256"})
            self.assertEqual(ev.read_stored({"checks": checks, "tuning_evidence": altered})["reason"],
                             "invalid_or_inconsistent_capture")
            self.assertEqual(ev.read_stored({"checks": {"psat": check(.01)}, "tuning_evidence": record})["reason"],
                             "invalid_or_inconsistent_capture")
        record = capture(checked=checks, raw=raw)
        altered = deepcopy(record)
        altered["pair_coverage"]["checks"][0]["state"] = "not_applicable"
        altered["sha256"] = ev._digest({k: v for k, v in altered.items() if k != "sha256"})
        self.assertEqual(ev.read_stored({"checks": checks, "tuning_evidence": altered})["reason"],
                         "invalid_or_inconsistent_capture")
        self.assertEqual(ev.read_stored({"checks": checks, "tuning_evidence": record,
                                        "psat_tuning": {"psat_after": 101., "psat_error_after": 0.}})["reason"],
                         "invalid_or_inconsistent_capture")

    def test_json_numeric_subclasses_replay_with_detached_operands(self):
        # Model values returned through Java bridges can be float subclasses;
        # JSON storage restores plain floats. Reconcile the persisted values.
        class EngineFloat(float):
            pass

        viscosity = [{"pressure": 80., "mu_o": 0.5202683469694519}]
        model_value = EngineFloat(0.5204533816963974)
        error = (model_value - viscosity[0]["mu_o"]) / viscosity[0]["mu_o"]
        checks = {"psat": check(0.), "mu_o": check(error, .1)}
        raw = pairs.capture_pairs(lab_dl=None, dl_rows=None, lab_viscosity=viscosity,
                                  viscosity_rows=[{"pressure": 80., "mu_o": model_value}],
                                  psat_model=100., summary_model=None, checks=checks)
        self.assertIs(type(raw["series"]["mu_o"][0]["model_value"]), EngineFloat)
        record = capture(viscosity=viscosity, checked=checks, raw=raw)
        self.assertEqual(coverage(record)["mu_o"]["state"], "complete_positive_targets")
        self.assertEqual(coverage(record)["mu_o"]["legacy_aggregate"], "consistent")
        self.assertEqual(ev.read_stored({"checks": checks, "tuning_evidence": record}), record)
