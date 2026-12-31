"""What QC found in a submitted version, and the justifications its approval needs (#815).

M0A's approved rule (#446, point 3): a material warning is accepted only with the engineer's justification, tied to
the exact finding. Here a finding is one the submission recorded: a validator warning, or a warning or failure of the
QC notebook's qc_summary.json for geological, rock and well models. Its class is the maintainer's: for the
rock, geological and well rules, validators/qc_rule_set.py (#811); for a fluid warning, the approved fluid policy
(#667), of which only the classes are used (#818): its evaluation and acceptance stay out of production code.

- material: a person approving the version justifies it, or nothing is recorded;
- mandatory: it blocks the approval (#818), and nothing overrides it: the version is corrected and resubmitted, or
  rejected. A check that didn't run isn't a finding, so it doesn't block;
- advisory, or a check nobody classed (None): shown, and needs nothing.

The justifications are recorded in audit_log, which is append-only, in the approval's transaction.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from .errors import INVALID_INPUT, ToolError

SCHEMA = "arsnt.warning_justification.v1"
TOOL, PROFILE = "review_warning_justification_v1", "core"
FIELDS = ("finding", "source", "status", "rule", "class", "text", "where", "needs_justification",
          "blocks_approval")

# validator warnings: (rule key, what tells two uses of a key apart) -> the source definition decided on
_VALIDATOR = {
    "geo": (("range", r"PERM[XYZ] has zero values", "geo.legacy.permeability_zero"),),
    "res": (("swof_pc", "", "rock.table.swof.pcow_nonincreasing"),
            ("swfn_pc", "", "rock.table.swfn.pcow_nonincreasing"),
            ("sgfn_pc", "", "rock.table.sgfn.pcog_nondecreasing"),
            ("endpoint_consistency", "kro at connate water differs", "rock.table.sgof.kro_connate_swof"),
            ("endpoint_consistency", "krow and krog differ", "rock.table.sof3.kro_last_equal"),
            *(("regions", rf"{t} tables .* are not used by SATNUM", f"rock.region.satnum.tables_used.{t.lower()}")
              for t in ("SWOF", "SGOF", "SWFN", "SGFN", "SOF3"))),
    "well": (("events", "has no control events", "well.legacy.event_required"),),
    "fluid": (("pvto_under_mu", "", "fluid.curve.pvto.undersaturated_mu"),
              ("visc_increasing", "PVDO", "fluid.curve.pvdo.viscosity_increasing"),
              ("visc_increasing", "PVDG", "fluid.curve.pvdg.viscosity_increasing"),
              ("pvtw_bw", "", "fluid.plausibility.pvtw.bw"), ("pvtw_mu", "", "fluid.plausibility.pvtw.mu_w"),
              *(("density_range", f"^{p} density", f"fluid.plausibility.density.{p}") for p in ("oil", "water", "gas")),
              ("rsvd_range", "", "fluid.depth.rsvd_range")),
}


def _validator_rule(kind: str, issue: dict) -> str | None:
    text = f"{issue['message']} {issue.get('where') or ''}"
    return next((rule for key, pattern, rule in _VALIDATOR[kind]
                 if key == issue["rule"] and re.search(pattern, text)), None)


def _matches_geo(row, area: str, check: str) -> bool:
    return row.area == area and (re.fullmatch(row.label, check) if row.pattern else row.label == check)


def _notebook_rule(kind: str, area: str, check: str, header: dict | None = None) -> str | None:
    if kind == "geo":
        from ..notebooks.runner import qc_kind
        from ..validators.geo_policy_review import NOTEBOOKS
        if header is None:
            raise ToolError(INVALID_INPUT, "Geological QC findings require their submitted version's header")
        # Use the exact selector used by the standard notebook runner, not the
        # generic model origin (deck imports need not use the grid notebook).
        family = "imported" if qc_kind(kind, header) == "geo_import" else "built"
        matches = [r for r in NOTEBOOKS[family] if _matches_geo(r, area, check)]
        if len(matches) == 1:
            return f"geo.{family}.{matches[0].id}"
        if matches or any(_matches_geo(r, area, check)
                          for other, rows in NOTEBOOKS.items() if other != family for r in rows):
            raise ToolError(INVALID_INPUT, f"Geological QC finding '{area}/{check}' does not uniquely match "
                            f"the submitted {family} notebook; run QC again and resubmit")
    elif kind == "well":
        from ..validators.well_extended_policy_review import NOTEBOOK
        return next((f"well.notebook.{r.id}" for r in NOTEBOOK if (r.area, r.label) == (area, check)), None)
    elif kind == "res":
        from ..validators.rock_diagnostics import RULES
        label = re.sub(r"^(SATNUM|region) \\S+: ", "", check)
        return next((r.rule_id for r in RULES if r.check == label and r.rule_id.split(".")[2] == area), None)
    return None


def _unclassified_source(rule: str) -> bool:
    # The owner explicitly excluded availability/descriptive source rows from
    # the approved rule set. Keep their identity, but give them no severity.
    from ..validators.geo_policy_review import NOTEBOOKS
    from ..validators.well_extended_policy_review import NOTEBOOK
    return (any(rule == f"geo.{family}.{r.id}" and r.kind != "predicate"
                for family, rows in NOTEBOOKS.items() for r in rows)
            or any(rule == f"well.notebook.{r.id}" and r.kind != "predicate" for r in NOTEBOOK))


def _class(rule: str | None, status: str) -> str | None:
    if rule is None:
        return None
    of = _decided().get(rule)
    if of is None:
        if _unclassified_source(rule):
            return None
        # A missing classified predicate is a configuration/evidence error,
        # not permission to downgrade the finding to unclassified.
        raise ToolError(INVALID_INPUT, f"QC source rule '{rule}' has no approved classification; "
                        "review the QC rule mapping before deciding")
    return of.get(status, of.get(None))


@lru_cache(maxsize=1)
def _decided() -> dict[str, dict]:
    """Each source definition's class, by outcome where the decision split it. Refused if a definition changed."""
    from ..validators.qc_rule_set import pinned
    out = {}
    for r in pinned()["rules"]:
        out.setdefault(r["source_id"], {})[r["on"]] = r["severity"]
    from ..fluid.approved_policy import APPROVED_POLICY_ID, APPROVED_POLICY_VERSION, get_approved_policy
    for r in get_approved_policy(APPROVED_POLICY_ID, APPROVED_POLICY_VERSION).rules:
        out[r.rule_id] = {None: r.severity}
    return out


def _summary(con, kind: str, h: dict) -> list[dict]:
    """The notebook's warnings and failures for this submission, or [] when it has no notebook. Refused when they are
    no longer those captured as it was submitted (#669)."""
    from . import auto_qc
    if kind not in auto_qc.KINDS:
        return []
    f = con.execute("SELECT path FROM files WHERE id = ?", (h["qc_report_file_id"],)).fetchone()
    path = Path(f["path"]).parent / "qc_summary.json" if f else None
    captured = auto_qc._latest_evidence(con, kind, h["id"], h["qc_report_file_id"], h["qc_ready_at"]) or {}
    if not path or not path.is_file():
        found = None
    else:
        raw = path.read_bytes()
        found = hashlib.sha256(raw).hexdigest()
    if captured.get("summary") == "present" and found != captured["summary_sha256"]:
        raise ToolError(INVALID_INPUT, f"{kind} {h['model_name']} v{h['version']}'s QC findings (qc_summary.json) "
                                       f"{'have changed' if found else 'are gone'} since it was submitted: the modeler "
                                       "returns the version to draft, runs QC again and resubmits")
    if not found:
        return []
    try:
        data = json.loads(raw)
        if int(data.get("version_id") or h["id"]) != h["id"]:       # a folder shared with another version's report
            return []
        return [{"area": x["area"], "check": x["check"], "status": x["status"], "detail": x.get("detail") or ""}
                for x in data.get("findings") or [] if x["status"] in ("warn", "fail")]
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ToolError(INVALID_INPUT, f"{kind} {h['model_name']} v{h['version']}'s QC findings (qc_summary.json) "
                                       f"can't be read ({type(e).__name__})") from None


def findings(con, kind: str, h: dict) -> list[dict]:
    """The submission's findings that aren't a pass, h its header. finding identifies one: a digest of the version,
    the submission and what it says, so a resubmission's is another."""
    if not h["qc_report_file_id"] or not h["qc_ready_at"]:
        return []
    rows = [("validator", "warn", _validator_rule(kind, w), w["message"], w.get("where"), w["rule"])
            for w in ((h["qc_json"] or {}).get("validator") or {}).get("warnings") or []]
    rows += [("notebook", x["status"], _notebook_rule(kind, x["area"], x["check"], h),
              f"{x['check']}: {x['detail']}" if x["detail"] else x["check"], None, x["area"])
             for x in _summary(con, kind, h)]
    out = {}
    for source, status, rule, text, where, key in rows:
        identity = {"schema": SCHEMA, "kind": kind, "version_id": h["id"], "report": h["qc_report_file_id"],
                    "submitted_at": h["qc_ready_at"], "source": source, "key": key, "status": status, "text": text,
                    "where": where}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        severity = _class(rule, status)
        out[digest] = dict(zip(FIELDS, (digest, source, status, rule, severity, text, where, severity == "material",
                                       severity == "mandatory")))
    return list(out.values())


def describe(f: dict) -> str:
    return f"{f['text']}{' (' + f['where'] + ')' if f['where'] else ''}"


def failed(found: list[dict]) -> str:
    """The mandatory failures that block an approval, in words, or ''."""
    return "; ".join(describe(f) for f in found if f["blocks_approval"])


def check(con, kind: str, h: dict, justifications: dict[str, str] | None) -> list[dict]:
    """The findings with their justifications, for record; refused when a material one has none, or a justification is
    blank or names something else."""
    name = f"{kind} {h['model_name']} v{h['version']}"
    given = dict(justifications or {})
    needed = {f["finding"]: f for f in findings(con, kind, h) if f["needs_justification"]}
    if stray := sorted(set(given) - set(needed)):
        raise ToolError(INVALID_INPUT, f"{', '.join(s[:12] for s in stray)}: not a material warning of {name} as it "
                                       "was submitted; look at its findings again, then decide")
    missing = [f for k, f in needed.items() if not (given.get(k) or "").strip()]
    if missing:
        raise ToolError(INVALID_INPUT, f"{name} has {len(missing)} material warning(s) to justify before it is "
                        "approved: " + "; ".join(f"[{f['finding'][:12]}] {describe(f)}" for f in missing)
                        + f". See them with `arsnt review readiness {kind} {h['id']} --json`", {"findings": missing})
    return [{**f, "justification": given[k].strip()} for k, f in needed.items()]


def _key(approval_id: int) -> str:
    return hashlib.sha256(f"approval:{int(approval_id)}".encode()).hexdigest()


def record(con, approval_id: int, kind: str, version_id: int, justified: list[dict]) -> None:
    """In the approval's transaction."""
    if not con.in_transaction:
        raise ValueError("justifications are recorded in the approval's transaction")
    if justified:
        con.execute("INSERT INTO audit_log(tool, profile, args_sha256, outcome) VALUES (?,?,?,?)",
                    (TOOL, PROFILE, _key(approval_id),
                     json.dumps({"schema": SCHEMA, "approval_id": approval_id, "kind": kind, "version_id": version_id,
                                 "justified": justified}, sort_keys=True)))


def recorded(con, approval_id: int) -> list[dict]:
    """The justifications an approval was recorded with."""
    r = con.execute("SELECT outcome FROM audit_log WHERE tool = ? AND profile = ? AND args_sha256 = ? "
                    "ORDER BY id DESC LIMIT 1", (TOOL, PROFILE, _key(approval_id))).fetchone()
    return json.loads(r[0])["justified"] if r else []
