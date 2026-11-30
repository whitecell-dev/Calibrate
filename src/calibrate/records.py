"""Canonical domain schemas and validation for CALIBRATE records."""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType

from .canonical import digest_of

ID_RE = re.compile(r"calibrate\.(decision|sweep|evidence|resolution)\.[A-Za-z0-9][A-Za-z0-9._-]*")
RECORD_TYPES = {"decision", "sweep", "evidence", "resolution"}


def validate_record(record: Mapping | dict) -> None:
    """Validate a record's schema and field rules. Raises ValueError on failure."""
    if not isinstance(record, Mapping):
        raise ValueError("record must be an object")
    record_id = record.get("id")
    if not isinstance(record_id, str) or not ID_RE.fullmatch(record_id):
        raise ValueError("invalid record id: must be calibrate.<type>.<name>")
    if type(record.get("version")) is not int or record["version"] < 1:
        raise ValueError("version must be a positive integer")
    if record.get("domain") != "calibrate":
        raise ValueError("domain must be 'calibrate'")
    rtype = record.get("record_type")
    if rtype not in RECORD_TYPES:
        raise ValueError("invalid record_type")
    expected_prefix = f"calibrate.{rtype}."
    if not record_id.startswith(expected_prefix):
        raise ValueError("record id prefix does not match record_type")
    if rtype == "decision":
        _validate_decision(record)
    elif rtype == "sweep":
        _validate_sweep(record)
    elif rtype == "evidence":
        _validate_evidence(record)
    elif rtype == "resolution":
        _validate_resolution(record)


def _validate_decision(record: Mapping | dict) -> None:
    for key in ("operator_id", "market_id", "commitment_timestamp"):
        value = record.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be nonblank text")
    probability = record.get("probability")
    if (
        type(probability) not in (int, float)
        or isinstance(probability, bool)
        or not (0.0 <= float(probability) <= 1.0)
    ):
        raise ValueError("probability must be a number in [0, 1]")


def _validate_sweep(record: Mapping | dict) -> None:
    if not isinstance(record.get("market_ids"), list) or not record["market_ids"]:
        raise ValueError("market_ids must be a nonempty list")
    probability = record.get("probability")
    if type(probability) not in (int, float) or isinstance(probability, bool):
        raise ValueError("probability must be a number")


def _validate_evidence(record: Mapping | dict) -> None:
    if not isinstance(record.get("artifact_ref"), str) or not record["artifact_ref"].strip():
        raise ValueError("artifact_ref must be nonblank text")


def _validate_resolution(record: Mapping | dict) -> None:
    if record.get("outcome") not in {"yes", "no"}:
        raise ValueError("outcome must be 'yes' or 'no'")
    if not isinstance(record.get("resolved_at"), str) or not record["resolved_at"].strip():
        raise ValueError("resolved_at must be nonblank text")
    if record.get("market_id") is not None:
        if not isinstance(record["market_id"], str) or not record["market_id"].strip():
            raise ValueError("market_id must be nonblank text when present")
    decision_refs = record.get("decision_refs", [])
    if not isinstance(decision_refs, list) or not all(
        isinstance(ref, str) and ref.strip() for ref in decision_refs
    ):
        raise ValueError("decision_refs must be a list of nonblank strings")


def make_decision_record(
    record_id: str,
    version: int,
    *,
    operator_id: str,
    market_id: str,
    probability: float,
    commitment_timestamp: str,
) -> dict:
    """Build an unsealed decision record dict (digest computed by seal)."""
    return {
        "id": record_id,
        "version": version,
        "domain": "calibrate",
        "record_type": "decision",
        "operator_id": operator_id,
        "market_id": market_id,
        "probability": float(probability),
        "commitment_timestamp": commitment_timestamp,
    }


def make_sweep_record(record_id, version, *, market_ids, probability, commitment_timestamp):
    return {
        "id": record_id,
        "version": version,
        "domain": "calibrate",
        "record_type": "sweep",
        "market_ids": list(market_ids),
        "probability": float(probability),
        "commitment_timestamp": commitment_timestamp,
    }


def make_evidence_record(record_id, version, *, artifact_ref, description=""):
    return {
        "id": record_id,
        "version": version,
        "domain": "calibrate",
        "record_type": "evidence",
        "artifact_ref": artifact_ref,
        "description": description,
    }


def make_resolution_record(
    record_id, version, *, outcome, resolved_at, decided_by, market_id=None, decision_refs=None
):
    return {
        "id": record_id,
        "version": version,
        "domain": "calibrate",
        "record_type": "resolution",
        "outcome": outcome,
        "resolved_at": resolved_at,
        "decided_by": decided_by,
        "market_id": market_id,
        "decision_refs": list(decision_refs) if decision_refs is not None else [],
    }


def seal(record: dict) -> MappingProxyType:
    """Return an immutable copy of the record with its digest field set.

    Sealed records are read-only in memory: mutating a sealed record would
    desync its content from its pinned digest. Builders (make_*_record) remain
    mutable; only the sealed output is frozen.
    """
    sealed = dict(record)
    sealed["digest"] = digest_of(sealed)
    validate_record(sealed)
    return MappingProxyType(sealed)
