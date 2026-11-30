"""Deterministic serialization and SHA3-256 digest for CALIBRATE records."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json


def canonical_bytes(payload) -> bytes:
    """Canonical UTF-8 bytes: sorted keys, compact separators, no trailing newline."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest_hex(payload) -> str:
    """SHA3-256 hex digest of the canonical bytes, digest field excluded."""
    digest_input = {k: v for k, v in payload.items() if k != "digest"}
    return hashlib.sha3_256(canonical_bytes(digest_input)).hexdigest()


def digest_of(payload) -> str:
    """Formatted digest: sha3-256:<hex>."""
    return "sha3-256:" + digest_hex(payload)


def evidence_ref(record_id: str, digest_hex_value: str) -> str:
    """Convergence-acceptable evidence ref: artifact:<record_id>:sha3-256:<hex>."""
    return f"artifact:{record_id}:sha3-256:{digest_hex_value}"


def verify_digest(record: Mapping | dict) -> bool:
    """True if the record's stored digest matches a recomputed digest."""
    if not isinstance(record, Mapping) or "digest" not in record:
        return False
    return record["digest"] == digest_of(record)


def verify_integrity(record: dict) -> bool:
    """Record integrity: the stored digest matches the recomputed digest.

    Pure record-integrity check: no Convergence involvement and no
    authority-state check. A challenged or superseded record can still pass
    integrity while failing current-authority verification.
    """
    return verify_digest(record)
