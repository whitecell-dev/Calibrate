"""Convergence claim/transition integration for CALIBRATE domain records."""

from __future__ import annotations

from pathlib import Path

from convergence.applicability import resolve as applicability_resolve
from convergence.claims import (
    AuthorityStore,
    ensure_layout,
)

from .canonical import digest_hex, evidence_ref, verify_digest, verify_integrity


AUTHORITATIVE_STATES = {"AUTHORIZED", "ACTIVE"}


class CalibrateAuthority:
    """Thin adapter over Convergence's AuthorityStore for calibrate records.

    CALIBRATE owns domain records, digesting and scoring. Convergence owns
    claim versions and the AUTHORIZED / ACTIVE / CHALLENGE / SUPERSEDED
    lifecycle. This adapter never writes transitions.jsonl by hand and never
    reimplements Convergence claim validation or applicability resolution.
    """

    def __init__(self, convergence_root):
        self.root = Path(convergence_root)
        ensure_layout(self.root)
        self.store = AuthorityStore(self.root)

    # -- claim lifecycle ---------------------------------------------------

    def commit_decision(self, sealed_record: dict, *, actor: str, timestamp: str) -> dict:
        """Record a CANDIDATE claim, then authorize and activate it.

        The record must already be sealed (carry a valid digest). The digest is
        pinned as a Convergence evidence ref.
        """
        claim_id = sealed_record["id"]
        version = sealed_record["version"]
        digest_value = digest_hex(sealed_record)
        scope = {"domain": "calibrate", "record_type": "decision"}
        statement = (
            f"Operator {sealed_record['operator_id']} committed a "
            f"{int(sealed_record['probability'] * 100)}% forecast for market "
            f"{sealed_record['market_id']}."
        )
        self.store.record_rule(
            {
                "id": claim_id,
                "version": version,
                "scope": scope,
                "claim": statement,
                "evidence_refs": [evidence_ref(claim_id, digest_value)],
            }
        )
        self.store.transition(
            {
                "event": "AUTHORIZED",
                "id": claim_id,
                "version": version,
                "approval_ref": claim_id,
                "actor": actor,
                "timestamp": timestamp,
            }
        )
        self.store.transition(
            {
                "event": "ACTIVE",
                "id": claim_id,
                "version": version,
                "actor": actor,
                "timestamp": timestamp,
            }
        )
        return self.store.state(claim_id, version)

    def challenge(self, claim_id: str, version: int, *, counterevidence_ref: str, actor: str, timestamp: str) -> str:
        """Mark a claim SUSPECT with a counterevidence ref."""
        self.store.transition(
            {
                "event": "CHALLENGE",
                "id": claim_id,
                "version": version,
                "counterevidence_ref": counterevidence_ref,
                "actor": actor,
                "timestamp": timestamp,
            }
        )
        return self.store.state(claim_id, version)

    def resolve(self, claim_id: str, version: int, *, actor: str, timestamp: str) -> str:
        """Resolve a challenged claim: AUTHORIZED with pending refs, then ACTIVE."""
        pending_refs = sorted(self.store.pending.get((claim_id, version), set()))
        self.store.transition(
            {
                "event": "AUTHORIZED",
                "id": claim_id,
                "version": version,
                "approval_ref": claim_id,
                "resolves": pending_refs,
                "actor": actor,
                "timestamp": timestamp,
            }
        )
        self.store.transition(
            {
                "event": "ACTIVE",
                "id": claim_id,
                "version": version,
                "actor": actor,
                "timestamp": timestamp,
            }
        )
        return self.store.state(claim_id, version)

    # -- queries ----------------------------------------------------------

    def state(self, claim_id: str, version: int):
        return self.store.state(claim_id, version)

    def active_decisions(self):
        """Convergence applicability resolution: only ACTIVE calibrate decisions."""
        rules = self.store.rules
        return applicability_resolve(
            rules, {"domain": "calibrate", "record_type": "decision"}
        )

    def claim_for(self, claim_id: str, version: int):
        for rule in self.store.rules:
            if rule["id"] == claim_id and rule["version"] == version:
                return rule
        return None

    # -- digest anchor verification --------------------------------------

    def verify_integrity(self, record: dict) -> bool:
        """Record integrity: digest valid and the digest is pinned in the
        corresponding Convergence claim's evidence_refs.

        Does NOT check whether the claim is currently ACTIVE or AUTHORIZED.
        A challenged or superseded record can remain historically intact while
        failing current-authority verification.
        """
        if not verify_integrity(record):
            return False
        claim = self.claim_for(record["id"], record["version"])
        if claim is None:
            return False
        digest_value = digest_hex(record)
        expected_ref = evidence_ref(record["id"], digest_value)
        return expected_ref in claim.get("evidence_refs", [])

    def verify_anchor(self, record: dict) -> bool:
        """True if the record's integrity holds AND the claim currently holds
        authority (AUTHORIZED or ACTIVE).

        Composes record-integrity verification with the current Convergence
        authority state. Authority state is read fresh from Convergence on
        every call; nothing is cached locally.
        """
        if not self.verify_integrity(record):
            return False
        claim = self.claim_for(record["id"], record["version"])
        return claim.get("state") in AUTHORITATIVE_STATES


def verify_anchor(store: AuthorityStore, record: dict) -> bool:
    """Module-level convenience: verify an anchor against an existing store."""
    return CalibrateAuthority(store.root).verify_anchor(record)
