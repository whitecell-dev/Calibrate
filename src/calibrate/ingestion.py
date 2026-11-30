"""Ingestion of saved decision fixtures only.

Both loaders normalize their input to the same sealed DecisionRecord. Neither
path writes to Convergence or to the authority ledger; that is the caller's job
through CalibrateAuthority.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType

from .records import make_decision_record, make_resolution_record, seal


def load_decision_json(path) -> MappingProxyType:
    """Load a decision record from a JSON fixture file and seal it."""
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("decision JSON fixture must be an object")
    return seal(record)


def _parse_markdown(text: str) -> dict:
    record_id = None
    fields = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if ":" in stripped and record_id is None:
                _, _, value = stripped.partition(":")
                record_id = value.strip()
            continue
        if ":" not in stripped:
            continue
        key, _, value = stripped.partition(":")
        key = key.strip()
        value = value.strip()
        if key == "id":
            record_id = value
        else:
            fields[key] = value
    if not record_id:
        raise ValueError("markdown fixture must declare an id")
    fields["id"] = record_id
    fields["version"] = int(fields.get("version", 1))
    fields["probability"] = float(fields.get("probability", 0.0))
    return fields


def load_decision_markdown(path) -> MappingProxyType:
    """Load a decision record from a Markdown fixture file and seal it."""
    fields = _parse_markdown(Path(path).read_text(encoding="utf-8"))
    return seal(
        make_decision_record(
            record_id=fields["id"],
            version=fields["version"],
            operator_id=fields["operator_id"],
            market_id=fields["market_id"],
            probability=fields["probability"],
            commitment_timestamp=fields["commitment_timestamp"],
        )
    )


def load_manifold_fixture(path) -> MappingProxyType:
    """Read-only public market/resolution fixture -> resolution record.

    No trading, no execute path, no live API. The fixture is public reference
    data; the produced record is a CALIBRATE resolution record, sealed and
    versioned.
    """
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(fixture, dict):
        raise ValueError("manifold fixture must be an object")
    market_id = fixture.get("market_id") or fixture.get("id")
    if not market_id:
        raise ValueError("manifold fixture must declare a market id")
    outcome = fixture.get("outcome") or fixture.get("resolution")
    if outcome not in {"yes", "no"}:
        raise ValueError("manifold fixture must resolve to 'yes' or 'no'")
    resolved_at = fixture.get("resolved_at") or fixture.get("resolution_time")
    if not resolved_at:
        raise ValueError("manifold fixture must declare a resolution time")
    record_id = f"calibrate.resolution.{market_id}"
    return seal(
        make_resolution_record(
            record_id=record_id,
            version=1,
            outcome=outcome,
            resolved_at=str(resolved_at),
            decided_by="manifold-fixture",
            market_id=market_id,
        )
    )
