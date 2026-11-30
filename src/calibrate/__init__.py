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
]
