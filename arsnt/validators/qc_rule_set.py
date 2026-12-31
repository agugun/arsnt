"""The QC rule set for rock, geological and well checks, version 1 (#811).

The class of each rule the maintainer decided on 2026-12-31 (Core #439, two comments), on the source definitions of the
#792 register. Only its material class is in use: an approval needs a justification of each material warning (#815,
core/warning_review.py). Its mandatory class blocks nothing yet: that needs the maintainer's approval of this version.
No limit changes, and every stricter existing check stays.

The fluid rules have their own approved set (arsnt/fluid/approved_policy.py).
"""
from __future__ import annotations

import hashlib
import json

from . import geo_policy_review as geo
from . import rock_policy_review as rock
from . import well_extended_policy_review as extended
from . import well_policy_review as well

SCHEMA = "arsnt.qc_rule_set.v1"
RULE_SET_ID = "rock_geo_well.approved_classification"
VERSION = 1
STATUS = "material_in_use_mandatory_inactive"
DECISIONS = {"A": "agugun/arsnt#439, 2026-12-31T10:26:49Z", "B": "agugun/arsnt#439, 2026-12-31T12:50:10Z"}

# (decision and topic, the topic in words, its class, its source definitions)
TOPICS = (
    ("A1", "relative permeability within [0, 1]", "mandatory", """
        rock.numeric.swof.krw rock.numeric.swof.krow rock.numeric.sgof.krg rock.numeric.sgof.krog
        rock.numeric.swfn.krw rock.numeric.sgfn.krg rock.numeric.sof3.krow rock.numeric.sof3.krog"""),
    ("A2", "curve shape and zero end points", "mandatory", """
        rock.table.swof.krw_nondecreasing rock.table.swof.krow_nonincreasing rock.table.swof.krw_first_zero
        rock.table.swof.krow_last_zero rock.table.sgof.sg_first_zero rock.table.sgof.krg_nondecreasing
        rock.table.sgof.krog_nonincreasing rock.table.sgof.krg_first_zero rock.table.sgof.krog_last_zero
        rock.table.swfn.krw_nondecreasing rock.table.swfn.krw_first_zero rock.table.sgfn.krg_nondecreasing
        rock.table.sgfn.krg_first_zero rock.table.sof3.krow_nondecreasing rock.table.sof3.krow_first_zero
        rock.table.sof3.krog_nondecreasing rock.table.sof3.krog_first_zero"""),
    ("A3", "required tables and properties", "mandatory", """
        rock.presence.saturation_functions rock.presence.family2_swfn rock.presence.family2_sof3
        rock.presence.rock rock.notebook.scal.swof_present geo.legacy.required_properties"""),
    ("A4", "region numbers 1..N without gaps", "mandatory", """
        rock.region.satnum.contiguous rock.region.rocknum.contiguous geo.legacy.pvtnum_contiguous"""),
    ("A5", "rock reference pressure and compressibility", "mandatory", """
        rock.numeric.rock.p_ref rock.numeric.rock.cr"""),
    ("A6", "pass / warn / fail comparisons", "material", """
        geo.built.tops_misfit geo.built.log_phi geo.built.log_perm geo.built.log_ntg
        well.notebook.perforated_length well.notebook.measured_volume"""),
    ("A7", "builder settings", "mandatory", """
        geo.built.permy_permx geo.built.kvkh"""),
    ("A8", "values that can be intentional", "material", """
        rock.notebook.scal.sgof_within_room geo.legacy.permeability_zero geo.built.hcpv
        geo.imported.nonpositive_poro"""),
    ("A9", "what each well must have", "mandatory", """
        well.legacy.prediction_bhp well.legacy.completion_required well.notebook.grid_extent
        well.notebook.trajectory_present well.notebook.producer_rates"""),
    ("A10", "well events", "material", """
        well.source.events.event_control_consistency well.source.events.event_date_uniqueness"""),
    ("B1", "rock tables are valid", "mandatory", """
        rock.presence.single_saturation_family rock.numeric.swof.sw rock.numeric.swof.pcow rock.numeric.sgof.sg
        rock.numeric.sgof.pcog rock.numeric.swfn.sw rock.numeric.swfn.pcow rock.numeric.sgfn.sg
        rock.numeric.sgfn.pcog rock.numeric.sof3.so rock.region_key.swof.satnum rock.region_key.sgof.satnum
        rock.region_key.swfn.satnum rock.region_key.sgfn.satnum rock.region_key.sof3.satnum
        rock.region_key.rock.region rock.table.swof.min_rows rock.table.swof.sw_increasing
        rock.table.sgof.min_rows rock.table.sgof.sg_increasing rock.table.swfn.min_rows
        rock.table.swfn.sw_increasing rock.table.sgfn.min_rows rock.table.sgfn.sg_increasing
        rock.table.sof3.min_rows rock.table.sof3.so_increasing"""),
    ("B2", "region and property arrays", "mandatory", """
        rock.region.satnum.array_read rock.region.satnum.array_length rock.region.satnum.integer_values
        rock.region.rocknum.array_read rock.region.rocknum.array_length rock.region.rocknum.integer_values
        rock.region.satnum.tables_cover.swof rock.region.satnum.tables_cover.sgof
        rock.region.satnum.tables_cover.swfn rock.region.satnum.tables_cover.sgfn
        rock.region.satnum.tables_cover.sof3 geo.legacy.array_read_exception geo.legacy.array_registration
        geo.legacy.array_length geo.legacy.actnum_binary geo.legacy.pvtnum_integer"""),
    ("B3", "grid values", "mandatory", """
        geo.legacy.cartesian_geometry geo.legacy.fraction_range geo.legacy.nonnegative geo.built.ntg_range
        geo.built.pore_volume_reproduction geo.imported.active_cells geo.imported.inverted_cells
        geo.imported.ntg_range geo.imported.positive_pv"""),
    ("B4", "references and files", "mandatory", """
        geo.legacy.version_exists geo.legacy.fault_upper_bounds geo.legacy.fault_reference
        geo.built.registered_files geo.imported.fault_bounds geo.imported.fault_reference
        geo.imported.registered_files well.source.events.event_well_reference well.legacy.version_exists
        well.legacy.wells_required well.legacy.group_parent well.legacy.group_loop well.legacy.well_group
        well.legacy.group_control_ref well.notebook.geo_files"""),
    ("B5", "well path and completions", "mandatory", """
        well.source.trajectory.md_monotonic well.source.trajectory.tvd_le_md
        well.source.completions.completion_md_bounds well.source.completions.completion_ijk_bounds
        well.source.completions.completion_diameter_positive well.legacy.tvd_md well.legacy.completion_md_range
        well.legacy.completion_no_trajectory well.legacy.completion_grid well.notebook.station_spacing"""),
    ("B6", "schedule and controls", "mandatory", """
        well.legacy.completion_date well.legacy.event_date well.legacy.event_start well.legacy.control_type
        well.legacy.required_target well.legacy.thp_vfp well.legacy.injection_rate well.legacy.history_rates
        well.notebook.injector_phase well.notebook.open_perforations well.notebook.start_date"""),
    ("B7", "rock warnings", "material", """
        rock.table.swof.pcow_nonincreasing rock.table.sgof.kro_connate_swof rock.table.swfn.pcow_nonincreasing
        rock.table.sgfn.pcog_nondecreasing rock.table.sof3.kro_last_equal rock.region.satnum.tables_used.swof
        rock.region.satnum.tables_used.sgof rock.region.satnum.tables_used.swfn
        rock.region.satnum.tables_used.sgfn rock.region.satnum.tables_used.sof3
        rock.notebook.scal.mobile_oil_window rock.notebook.scal.kro_connate rock.notebook.scal.pcow_trend"""),
    ("B8", "geological warnings", "material", """
        geo.built.zone_pinched geo.built.shared_column geo.built.layer_log_coverage geo.built.logged_well_tops
        geo.built.poro_clip geo.built.perm_clip geo.imported.collapsed_cells geo.imported.high_poro
        geo.imported.high_perm geo.imported.kvkh geo.imported.well_grid_intersection
        geo.imported.well_active_intersection"""),
    ("B9", "well warnings", "material", """
        well.notebook.head_offset well.notebook.dogleg well.notebook.overlap well.notebook.perforated_perm
        well.notebook.below_owc well.notebook.above_goc well.notebook.history_months well.notebook.rate_spike
        well.notebook.history_bhp well.notebook.history_prediction_overlap well.notebook.prediction_jump"""),
    ("B10", "wells that never flow", "material", """
        well.legacy.event_required well.notebook.well_opens"""),
    ("B11", "context only", "advisory", """
        rock.notebook.rock.cr_range geo.built.loo_phi geo.built.mean_phi geo.imported.depth_range
        geo.imported.active_layers"""),

)
# decided otherwise than the rest of their topic
EXCEPTIONS = {
    "rock.notebook.scal.swof_present": "advisory",
    "well.notebook.grid_extent": "material",
    "well.notebook.producer_rates": "advisory",
}
# one source check decided with two classes, by its outcome: two rules
SPLIT = {
    "well.notebook.perforated_length": (("fail", "outside", "mandatory"), ("warn", "partly_outside", "material")),
    "well.source.events.event_control_consistency": (("fail", "invalid", "mandatory"),
                                                     ("warn", "no_control", "material")),
}
# the only reasons the decisions give for a rule not to apply
NOT_APPLICABLE = {
    **{i: ("table_not_normalized",) for i in TOPICS[0][3].split()},
    "geo.built.permy_permx": ("imported_grid",),
    "geo.built.kvkh": ("imported_grid",),
    "well.notebook.trajectory_present": ("completions_by_cell",),
    "well.legacy.completion_required": ("well_never_opens",),
}
# SHA-256 of rule_set(). It changes with a decision or a source definition: either needs a new version
SHA256 = "d44c24afdb3e2848e25d93dc4600392ad4b98f08d748181769ddc7be5615639d"


def _digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def source_rows():
    """Project exact merged review-local source definitions, not runtime rules."""
    for metric, field in zip(rock.review_catalog("METRIC")["rules"],
                             rock.review_catalog("FIELD")["rules"], strict=True):
        m = metric["source_definition"]
        f = field["source_definition"]
        if m["rule_id"] != f["rule_id"]:
            raise ValueError("Rock review catalogs must share rule identities")
        definition = m["definition"]
        unit = definition.get("unit", "")
        field_unit = f["definition"].get("unit", "")
        yield dict(
            source_id=m["rule_id"], source_inventory="rock", source_family=m["family"],
            source_criterion=definition["criterion"],
            source_signal=(m["legacy_severity"] or "no legacy severity"),
            source_locator=(m["legacy_source"] or "arsnt/validators/rock_qc_dataset.py")
            + (f":{m['legacy_key']}" if m["legacy_key"] else ""),
            source_units=(f"METRIC={unit}; FIELD={field_unit}" if unit or field_unit else
                          "unit system dependent; see pinned definition" if "stored unit system" in definition["criterion"] else ""),
            source_definition_sha256=_digest([metric, field]),
        )

    def item(inventory, family, row, source):
        legacy = family == "legacy"
        return dict(
            source_id=row["review_id"], source_inventory=inventory, source_family=family,
            source_criterion=row["criterion"],
            source_signal=(row["severity"] if legacy else " ".join(row.get("statuses", row.get("possible_source_statuses", ())))),
            source_locator=source + ":" + (row["key"] if legacy else
                                              f"{row['area']}/{row.get('label', row.get('check'))}"),
            source_units="", source_definition_sha256=_digest(row),
        )

    catalog = geo.review_catalog()
    for row in catalog["legacy_branches"]:
        yield item("geo", "legacy", row, "arsnt/validators/geo.py")
    for family, rows in catalog["notebook_findings"].items():
        source = "arsnt/notebooks/geo_qc_lib.py" if family == "built" else "arsnt/notebooks/geo_import_qc_lib.py"
        for row in rows:
            yield item("geo", family, row, source)

    for row in well.review_catalog()["rules"]:
        yield item("well", "dataset", row, well.SOURCE)
    catalog = extended.review_catalog()
    for row in catalog["legacy_branches"]:
        yield item("well", "legacy", row, "arsnt/validators/well.py")
    for row in catalog["notebook_findings"]:
        yield item("well", "notebook", row, "arsnt/notebooks/well_qc_lib.py")


def decided() -> dict[str, dict]:
    """Each decided source definition: its decision, and its class (by outcome when the decision split it)."""
    out = {}
    for ref, topic, severity, ids in TOPICS:
        for i in ids.split():
            if i in out:
                raise ValueError(f"{i} is decided twice")
            split = SPLIT.get(i)
            out[i] = {"decision": ref, "topic": topic,
                      "severity": {on: s for on, _, s in split} if split else EXCEPTIONS.get(i, severity)}
    return out


def rule_set() -> dict:
    """The rules, by ID, with the source definition each was decided on. on: the source outcome the rule is about,
    None for every outcome that isn't a pass."""
    source = {r["source_id"]: r for r in source_rows()}
    rules = []
    for i, d in decided().items():
        parts = [(on, f"{i}.{name}", s) for on, name, s in SPLIT[i]] if i in SPLIT else [(None, i, d["severity"])]
        rules += [{"rule_id": rid, "version": 1, "severity": s, "source_id": i, "on": on,
                   "not_applicable_reasons": list(NOT_APPLICABLE.get(i, ())), "decision": d["decision"],
                   "source_definition_sha256": source[i]["source_definition_sha256"]} for on, rid, s in parts]
    return {"schema": SCHEMA, "rule_set_id": RULE_SET_ID, "version": VERSION, "decisions": DECISIONS,
            "rules": sorted(rules, key=lambda r: r["rule_id"])}


def pinned() -> dict:
    """The rule set, refused when it isn't the version decided on."""
    s = rule_set()
    if (found := _digest(s)) != SHA256:
        raise ValueError(f"QC rule set v{VERSION} is not the one decided on ({found}): a source definition or a "
                         "decision changed, which needs a new version")
    return s
