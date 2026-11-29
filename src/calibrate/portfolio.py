"""Read-only projection rebuilds from canonical records.

Projections are disposable derived artifacts: never inputs to authority
decisions, never written as Convergence claims. Rebuilding is idempotent.
"""

from __future__ import annotations

import json
from pathlib import Path

from .canonical import verify_digest
from .scoring import brier


DIRECTORY_BY_TYPE = {
    "decision": "decisions",
    "sweep": "sweeps",
    "evidence": "evidence",
    "resolution": "resolutions",
}


def _load_sealed_records(records_dir: str, record_type: str) -> list[dict]:
    records = []
    directory = DIRECTORY_BY_TYPE.get(record_type, record_type)
    base = Path(records_dir) / directory
    if not base.exists():
        return records
    for path in sorted(base.rglob("v*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("record_type") == record_type and verify_digest(record):
            records.append(record)
    return records


def rebuild_projections(authority, records_dir: str = "records", output_path: str = "projections/operator-performance.json") -> dict:
    """Rebuild operator performance from active decisions only.

    Active decisions come from Convergence applicability resolution (ACTIVE
    state). SUSPECT/challenged decisions are absent. Decisions without a
    resolution are included as unresolved misses.
    """
    active = authority.active_decisions()
    active_keys = {(rule["id"], rule["version"]) for rule in active}

    decisions = _load_sealed_records(records_dir, "decision")
    resolutions = _load_sealed_records(records_dir, "resolution")
    resolution_by_market = {}
    for r in resolutions:
        market_id = r.get("market_id")
        if market_id:
            resolution_by_market.setdefault(market_id, []).append(r)

    operators = {}
    for decision in decisions:
        key = (decision["id"], decision["version"])
        if key not in active_keys:
            continue  # SUSPECT or otherwise non-active: absent from projections
        operator = decision["operator_id"]
        entry = operators.setdefault(
            operator, {"forecasts": 0, "resolved": 0, "unresolved": 0, "brier_sum": 0.0}
        )
        entry["forecasts"] += 1
        resolution = None
        for candidate in resolution_by_market.get(decision["market_id"], []):
            refs = candidate.get("decision_refs", [])
            if not refs or decision["id"] in refs:
                resolution = candidate
                break
        if resolution is None:
            entry["unresolved"] += 1
            continue
        outcome = 1 if resolution["outcome"] == "yes" else 0
        entry["resolved"] += 1
        entry["brier_sum"] += brier(decision["probability"], outcome)

    performance = {}
    for operator, entry in operators.items():
        resolved = entry["resolved"]
        performance[operator] = {
            "forecasts": entry["forecasts"],
            "resolved": resolved,
            "unresolved": entry["unresolved"],
            "mean_brier": entry["brier_sum"] / resolved if resolved else None,
        }

    output = {
        "derived_from": "calibrate canonical records + Convergence authority state",
        "note": "disposable projection, never authoritative, never an authority claim",
        "operators": performance,
    }
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output
