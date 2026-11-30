"""CALIBRATE adapter for Convergence: domain records, digesting, scoring, projections."""

from .authority import CalibrateAuthority, verify_anchor
from .canonical import (
    canonical_bytes,
    digest_hex,
    digest_of,
    evidence_ref,
    verify_digest,
    verify_integrity,
)
from .records import (
    make_decision_record,
    make_evidence_record,
    make_resolution_record,
    make_sweep_record,
    seal,
    validate_record,
)
from .ingestion import (
    ingest_trace_fixture,
    load_decision_json,
    load_decision_markdown,
    load_manifold_fixture,
    load_trace_fixture,
    normalize_trace,
)

__all__ = [
    "CalibrateAuthority",
    "verify_anchor",
    "canonical_bytes",
    "digest_hex",
    "digest_of",
    "evidence_ref",
    "verify_digest",
    "verify_integrity",
    "make_decision_record",
    "make_evidence_record",
    "make_resolution_record",
    "make_sweep_record",
    "seal",
    "validate_record",
    "ingest_trace_fixture",
    "load_decision_json",
    "load_decision_markdown",
    "load_manifold_fixture",
    "load_trace_fixture",
    "normalize_trace",
]
