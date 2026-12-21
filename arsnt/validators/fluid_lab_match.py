"""Read-only fit evidence from a captured fluid QC payload (#463).

Descriptive lab vs EOS experiment matches, not matches against stored deck
tables, a repeat of the tuning gate, or authorization to accept a revision.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass

from .fluid_numeric import StoredValue, stored_value


@dataclass(frozen=True)
class MatchRule:
    rule_id: str
    lab_series: str
    lab_column: str
    model_series: str
    model_column: str
    unit: str
    basis: str
    allow_zero: bool = False
    version: int = 1


RULES = (
    MatchRule("fluid.lab_match.cce.relative_volume", "cce", "relative_volume",
              "cce", "relative_volume", "V/Vsat", "CCE relative to saturation volume"),
    MatchRule("fluid.lab_match.dl.bo", "dl", "bo", "dl_lab_steps", "bo_d",
              "rm3/sm3", "DL relative to residual oil"),
    MatchRule("fluid.lab_match.dl.rs", "dl", "rs", "dl_lab_steps", "rs_d",
              "sm3/sm3", "DL ideal gas at standard conditions, relative to residual oil", True),
    MatchRule("fluid.lab_match.dl.oil_density", "dl", "oil_density", "dl_lab_steps",
              "oil_density", "kg/m3", "DL oil at the experiment pressure"),
    MatchRule("fluid.lab_match.viscosity.mu_o", "viscosity", "mu_o", "viscosity",
              "mu_o", "cP", "reservoir-fluid oil viscosity"),
)


@dataclass(frozen=True)
class Observation:
    pointer: str
    pressure: StoredValue
    value: StoredValue
    pressure_bar: float | None
    numeric_value: float | None
    pressure_issue: str | None
    value_issue: str | None


@dataclass(frozen=True)
class Pair:
    lab: Observation
    model_candidates: tuple[Observation, ...]
    state: str
    reason: str
    rounded_pressure_bar: float | None
    residual: float | None = None
    residual_pct: float | None = None
    relative_reason: str | None = None


@dataclass(frozen=True)
class FitStatistics:
    lab_count: int
    matched_count: int
    excluded_count: int
    relative_count: int
    relative_excluded_count: int  # among matched absolute pairs
    aare_pct: float | None
    rmse: float | None
    max_absolute_error: float | None
    mean_signed_error: float | None


@dataclass(frozen=True)
class MatchSeries:
    rule: MatchRule
    state: str
    model_count: int
    pairs: tuple[Pair, ...]
    invalid_model_pressures: tuple[Observation, ...]
    statistics: FitStatistics
    # All model observations in the permitted experiment series, including
    # unmatched grid points, for native overlays without rerunning EOS.
    model_observations: tuple[Observation, ...] = ()


@dataclass(frozen=True)
class LabMatchEvidence:
    version_id: int
    payload_sha256: str | None
    payload_schema: int | None
    sample: StoredValue | None
    source_state: str
    unit_system: str
    pressure_unit: str
    pressure_round_decimals: int
    series: tuple[MatchSeries, ...]


def _number(value, allow_zero):
    if value is None:
        return None, "missing"
    if type(value) not in (float, int):
        return None, "nonnumeric"
    try:
        v = float(value)
    except OverflowError:
        return None, "nonfinite"
    if not math.isfinite(v):
        return None, "nonfinite"
    if v < 0 or (v == 0 and not allow_zero):
        return None, "bound_violation"
    return v, None


def _observations(section, series, rows, column, allow_zero):
    for i, row in enumerate(rows):
        # These are JSON array indexes, not guessed spreadsheet cell addresses.
        pressure, value = row.get("pressure"), row.get(column)
        p, pi = _number(pressure, False)
        v, vi = _number(value, allow_zero)
        yield Observation(f"/{section}/{series}/{i}", stored_value(pressure), stored_value(value),
                          p, v, pi, vi)


def _key(observation):
    return round(observation.pressure_bar, 3) if observation.pressure_bar is not None else None


def _stable_average(values, *, squared=False):
    """Scale before summing to keep finite means/RMS for finite inputs."""
    scale = max(map(abs, values))
    if scale == 0:
        return 0.0
    if squared:
        normalized = math.fsum((v / scale) ** 2 for v in values) / len(values)
        return scale * math.sqrt(min(1.0, normalized))
    normalized = math.fsum(v / scale for v in values) / len(values)
    return scale * max(-1.0, min(1.0, normalized))


def _stats(pairs):
    residuals = [p.residual for p in pairs if p.state == "matched"]
    relative = [abs(p.residual_pct) for p in pairs if p.state == "matched" and p.residual_pct is not None]
    return FitStatistics(
        len(pairs), len(residuals), len(pairs) - len(residuals), len(relative), len(residuals) - len(relative),
        _stable_average(relative) if relative else None,
        _stable_average(residuals, squared=True) if residuals else None,
        max(map(abs, residuals)) if residuals else None,
        _stable_average(residuals) if residuals else None,
    )


def _rows(payload, section, name):
    rows = payload[section].get(name)
    if rows is None:
        return []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"/{section}/{name} must be an array of objects")
    for row in rows:
        # JSON scalar values only; malformed containers are source errors when
        # encountered in a relevant field, not a guessed observation.
        if isinstance(row.get("pressure"), (dict, list)):
            raise ValueError(f"/{section}/{name} pressure must be a scalar")
    return rows


def _match(rule, payload):
    lab = tuple(_observations("lab", rule.lab_series, _rows(payload, "lab", rule.lab_series),
                              rule.lab_column, rule.allow_zero))
    model = tuple(_observations("model", rule.model_series, _rows(payload, "model", rule.model_series),
                                rule.model_column, rule.allow_zero))
    counts = Counter(_key(o) for o in lab if o.pressure_issue is None)
    buckets = defaultdict(list)
    invalid_model_pressures = tuple(o for o in model if o.pressure_issue is not None)
    for o in model:
        if o.pressure_issue is None:
            buckets[_key(o)].append(o)
    pairs = []
    for o in lab:
        key = _key(o)
        candidates = tuple(buckets[key]) if key is not None else ()
        if o.pressure_issue:
            state, reason = "invalid", "invalid_lab_pressure"
        elif o.value_issue:
            state, reason = "invalid", "invalid_lab_value"
        elif counts[key] > 1:
            state, reason = "ambiguous", "duplicate_rounded_lab_pressure"
        elif not model:
            state, reason = "unmatched", "model_series_unavailable"
        elif invalid_model_pressures:
            # An unlocatable model row prevents a defensible uniquely keyed
            # population. Keep the invalid model pointers separately.
            state, reason = "unmatched", "invalid_model_pressure_population"
        elif len(candidates) > 1:
            state, reason = "ambiguous", "duplicate_rounded_model_pressure"
        elif not candidates:
            state, reason = "unmatched", "no_rounded_pressure_match"
        elif candidates[0].value_issue:
            state, reason = "invalid", "invalid_model_value"
        else:
            residual = candidates[0].numeric_value - o.numeric_value
            pct, rel_reason = None, None
            if o.numeric_value == 0:
                rel_reason = "zero_lab_denominator"
            else:
                pct = (residual / o.numeric_value) * 100
                if not math.isfinite(pct):
                    pct, rel_reason = None, "nonfinite_relative_residual"
            pairs.append(Pair(o, candidates, "matched", "rounded_pressure_match", key,
                              residual, pct, rel_reason))
            continue
        pairs.append(Pair(o, candidates, state, reason, key))
    pairs = tuple(pairs)
    statistics = _stats(pairs)
    if not lab:
        state = "no_lab_rows"
    elif not model:
        state = "model_unavailable"
    elif statistics.matched_count == 0:
        state = "no_matches"
    elif statistics.excluded_count:
        state = "partial"
    else:
        state = "complete"
    return MatchSeries(rule, state, len(model), pairs, invalid_model_pressures, statistics, model)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def evaluate_lab_matches(version_id: int, payload_bytes: bytes | None) -> LabMatchEvidence:
    """Project caller-selected captured fluid payload bytes, without filesystem or DB access.

    The existing fluid pipeline emits schema 1 with normalized METRIC absolute
    pressure; the caller must select the correct registered fluid payload.
    The hash/ID checks anchor evidence, but do NOT authenticate it, prove
    freshness, or bind these results to an accepted deck or QC run.
    """
    if type(version_id) is not int or version_id < 1:
        raise ValueError("fluid version ID must be a positive integer")
    if payload_bytes is None:
        empty = tuple(MatchSeries(rule, "payload_unavailable", 0, (), (), _stats(())) for rule in RULES)
        return LabMatchEvidence(version_id, None, None, None, "payload_unavailable", "METRIC", "bar absolute", 3, empty)
    if not isinstance(payload_bytes, bytes):
        raise TypeError("payload must be the original bytes or None")
    payload = json.loads(payload_bytes, object_pairs_hook=_unique_keys)
    if not isinstance(payload, dict) or type(payload.get("schema")) is not int or payload["schema"] != 1:
        raise ValueError("expected schema-1 fluid QC payload")
    if type(payload.get("version_id")) is not int or payload["version_id"] != version_id:
        raise ValueError("payload fluid version ID does not match expected revision")
    if not all(isinstance(payload.get(section), dict) for section in ("lab", "model")):
        raise ValueError("expected fluid QC payload lab and model objects")
    sample = payload.get("sample")
    if isinstance(sample, (dict, list)):
        raise ValueError("payload sample must be a scalar or null")
    sample = stored_value(sample) if sample is not None else None
    if (payload.get("unit_system", "METRIC") != "METRIC"
            or payload.get("pressure_reference", "absolute") != "absolute"):
        raise ValueError("expected normalized METRIC absolute-pressure fluid QC payload")
    return LabMatchEvidence(version_id, hashlib.sha256(payload_bytes).hexdigest(), 1, sample,
                            "captured_payload", "METRIC", "bar absolute", 3,
                            tuple(_match(rule, payload) for rule in RULES))
