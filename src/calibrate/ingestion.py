"""Ingestion of saved decision fixtures and imported AI execution traces.

Both decision loaders normalize their input to the same sealed record. Neither
path writes to Convergence or to the authority ledger; that is the caller's job
through CalibrateAuthority.

Trace ingestion is read-only with respect to Phoenix and Convergence: an
imported trace fixture is normalized, preserved as an independently inspectable
artifact, and referenced by a sealed CALIBRATE evidence record. The trace
explains what the agent did; CALIBRATE preserves what the human decided.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import MappingProxyType

from .canonical import digest_hex
from .records import make_decision_record, make_evidence_record, make_resolution_record, seal
from .storage import write_record, write_trace_artifact

TRACE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SPAN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

SPAN_KNOWN_KEYS = (
    "span_id",
    "parent_span_id",
    "name",
    "type",
    "model",
    "tools",
    "attributes",
    "timestamps",
)


def _validate_identifier(value, field: str, pattern) -> str:
    if not isinstance(value, str) or not value.strip() or not pattern.fullmatch(value):
        raise ValueError(f"{field} must be a valid identifier: {value!r}")
    return value


def normalize_trace(fixture: dict) -> dict:
    """Normalize an imported trace fixture into a deterministic trace dict.

    Validates the required structure, rejects malformed identifiers and invalid
    span relationships, and preserves optional metadata without manufacturing
    missing values. The input fixture is not modified.
    """
    if not isinstance(fixture, dict):
        raise ValueError("trace fixture must be an object")
    trace_id = _validate_identifier(fixture.get("trace_id"), "trace_id", TRACE_ID_RE)

    session_id = fixture.get("session_id")
    if session_id is not None:
        _validate_identifier(session_id, "session_id", TRACE_ID_RE)

    source = fixture.get("source")
    if source is not None and (not isinstance(source, str) or not source.strip()):
        raise ValueError("source must be nonblank text")

    timestamps = fixture.get("timestamps")
    if timestamps is not None and not isinstance(timestamps, dict):
        raise ValueError("timestamps must be an object")

    spans = fixture.get("spans", [])
    if not isinstance(spans, list):
        raise ValueError("spans must be a list")

    normalized_spans = []
    span_ids = set()
    for span in spans:
        if not isinstance(span, dict):
            raise ValueError("each span must be an object")
        span_id = _validate_identifier(span.get("span_id"), "span_id", SPAN_ID_RE)
        if span_id in span_ids:
            raise ValueError(f"duplicate span_id: {span_id}")
        span_ids.add(span_id)

        parent = span.get("parent_span_id")
        if parent is not None:
            _validate_identifier(parent, "parent_span_id", SPAN_ID_RE)

        normalized = {"span_id": span_id}
        if parent is not None:
            normalized["parent_span_id"] = parent
        for key in SPAN_KNOWN_KEYS:
            if key == "span_id" or key == "parent_span_id":
                continue
            if key in span:
                normalized[key] = span[key]
        normalized_spans.append(normalized)

    # Validate parent relationships: parent must reference an existing span and
    # no span may be its own parent.
    for span in normalized_spans:
        parent = span.get("parent_span_id")
        if parent is not None:
            if parent == span["span_id"]:
                raise ValueError(f"span {span['span_id']} is its own parent")
            if parent not in span_ids:
                raise ValueError(
                    f"span {span['span_id']} references unknown parent {parent}"
                )

    # Detect cycles by walking parent pointers from every span.
    parents = {s["span_id"]: s.get("parent_span_id") for s in normalized_spans}
    for start in span_ids:
        visited: set[str] = set()
        node: str | None = start
        while node is not None:
            if node in visited:
                raise ValueError(f"cycle detected in span ancestry at {node}")
            visited.add(node)
            node = parents[node]

    return {
        "trace_id": trace_id,
        "session_id": session_id,
        "source": source,
        "timestamps": timestamps,
        "spans": normalized_spans,
    }


def load_trace_fixture(path) -> MappingProxyType:
    """Load and normalize a trace fixture file (read-only).

    Returns an immutable normalized trace dict. Does not write to disk, does not
    contact Phoenix or any external service, and does not touch Convergence.
    """
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(fixture, dict):
        raise ValueError("trace fixture must be an object")
    return MappingProxyType(normalize_trace(fixture))


def _evidence_description(trace: MappingProxyType | dict) -> str:
    parts = [f"Imported AI execution trace {trace['trace_id']}"]
    source = trace.get("source")
    if source:
        parts.append(f"from {source}")
    session_id = trace.get("session_id")
    if session_id:
        parts.append(f"session {session_id}")
    return " ".join(parts)


def ingest_trace_fixture(
    path,
    records_dir: str = "records",
    evidence_id: str | None = None,
    version: int = 1,
) -> tuple[MappingProxyType, Path]:
    """Ingest a trace fixture into a sealed CALIBRATE evidence record.

    The imported trace is preserved as an independently inspectable artifact
    (written atomically) and referenced by a sealed evidence record whose
    ``artifact_ref`` pins the trace's content digest. Neither Phoenix nor
    Convergence is contacted; the authority lifecycle is unchanged.

    Returns the sealed evidence record and the artifact path.
    """
    trace = load_trace_fixture(path)
    trace_id = trace["trace_id"]

    # Preserve the trace as an independently inspectable artifact.
    artifact_path = write_trace_artifact(records_dir, trace_id, version, trace)
    trace_digest_value = digest_hex(dict(trace))
    artifact_ref = f"trace:{trace_id}:sha3-256:{trace_digest_value}"

    if evidence_id is None:
        evidence_id = f"calibrate.evidence.trace-{trace_id}"

    evidence_record = make_evidence_record(
        record_id=evidence_id,
        version=version,
        artifact_ref=artifact_ref,
        description=_evidence_description(trace),
    )
    sealed = seal(evidence_record)
    write_record(records_dir, sealed)
    return sealed, artifact_path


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
