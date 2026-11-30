"""End-to-end authority anchor test.

Covers the full path: canonical record -> digest -> Convergence claim with a
pinned digest ref -> authorize/activate -> digest verification -> challenge ->
applicability exclusion -> resolve via store.pending -> reactivate -> ACTIVE ->
mutated record fails verify_anchor.

This fails if the adapter merely writes files beside Convergence instead of
respecting its authority lifecycle.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from calibrate.authority import CalibrateAuthority
from calibrate.canonical import digest_hex, evidence_ref, verify_digest
from calibrate.records import make_decision_record, seal


class TestAuthorityAnchor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="calibrate-authority-anchor-")
        self.root = Path(self.tmp) / ".convergence"
        self.auth = CalibrateAuthority(self.root)

    def _build_record(self):
        record = make_decision_record(
            record_id="calibrate.decision.alpha-1",
            version=1,
            operator_id="op-42",
            market_id="market-X",
            probability=0.78,
            commitment_timestamp="2026-01-01T00:00:00Z",
        )
        return seal(record)

    def test_full_lifecycle(self):
        # 1. Build canonical decision record.
        # 2. Compute digest.
        sealed = self._build_record()
        digest_value = digest_hex(sealed)
        self.assertTrue(sealed["digest"].startswith("sha3-256:"))
        self.assertEqual(sealed["digest"], "sha3-256:" + digest_value)

        # 3. Create Convergence claim with pinned digest ref.
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        pinned_ref = evidence_ref(sealed["id"], digest_value)

        # 4. Authorize and activate via AuthorityStore.transition (done in commit_decision).
        self.assertEqual(self.auth.state(sealed["id"], 1), "ACTIVE")

        # 5. Verify digest matches the pinned ref.
        self.assertTrue(self.auth.verify_anchor(sealed))
        claim = self.auth.claim_for(sealed["id"], 1)
        self.assertIsNotNone(claim)
        self.assertIn(pinned_ref, claim["evidence_refs"])

        # 6. Add CHALLENGE.
        counterevidence = evidence_ref("calibrate.evidence.counter-1", "00" * 32)
        self.auth.challenge(
            sealed["id"],
            1,
            counterevidence_ref=counterevidence,
            actor="bob",
            timestamp="2026-01-02T00:00:00Z",
        )
        self.assertEqual(self.auth.state(sealed["id"], 1), "SUSPECT")

        # 7. Verify applicability.resolve excludes the decision.
        active = self.auth.active_decisions()
        self.assertEqual(
            [r for r in active if r["id"] == sealed["id"]],
            [],
            "challenged decision must not appear in applicability resolution",
        )

        # 8. Resolve using store.pending refs, then reactivate.
        self.auth.resolve(
            sealed["id"],
            1,
            actor="alice",
            timestamp="2026-01-03T00:00:00Z",
        )

        # 9. Verify final state is ACTIVE.
        self.assertEqual(self.auth.state(sealed["id"], 1), "ACTIVE")
        self.assertTrue(self.auth.verify_anchor(sealed))

        # 10. Mutate the underlying decision record and verify verify_anchor() fails.
        mutated = dict(sealed)
        mutated["probability"] = 0.99
        self.assertFalse(self.auth.verify_anchor(mutated))

    # -- separated integrity vs authority ---------------------------------

    def test_active_claim_integrity_and_authority_pass(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        self.assertTrue(self.auth.verify_integrity(sealed))
        self.assertTrue(self.auth.verify_anchor(sealed))

    def test_authorized_claim_integrity_and_authority_pass(self):
        sealed = self._build_record()
        self.auth.store.record_rule(
            {
                "id": sealed["id"],
                "version": sealed["version"],
                "scope": {"domain": "calibrate", "record_type": "decision"},
                "claim": "authorized forecast",
                "evidence_refs": [evidence_ref(sealed["id"], digest_hex(sealed))],
            }
        )
        self.auth.store.transition(
            {
                "event": "AUTHORIZED",
                "id": sealed["id"],
                "version": sealed["version"],
                "approval_ref": sealed["id"],
                "actor": "alice",
                "timestamp": "2026-01-01T00:00:00Z",
            }
        )
        self.assertEqual(self.auth.state(sealed["id"], 1), "AUTHORIZED")
        self.assertTrue(self.auth.verify_integrity(sealed))
        self.assertTrue(self.auth.verify_anchor(sealed))

    def test_challenged_claim_integrity_passes_authority_fails(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        counterevidence = evidence_ref("calibrate.evidence.counter-1", "00" * 32)
        self.auth.challenge(
            sealed["id"],
            1,
            counterevidence_ref=counterevidence,
            actor="bob",
            timestamp="2026-01-02T00:00:00Z",
        )
        self.assertEqual(self.auth.state(sealed["id"], 1), "SUSPECT")
        # Historical integrity survives the challenge.
        self.assertTrue(self.auth.verify_integrity(sealed))
        # Current authority no longer holds.
        self.assertFalse(self.auth.verify_anchor(sealed))
        # Applicability resolution excludes the challenged decision.
        active = self.auth.active_decisions()
        self.assertEqual(
            [r for r in active if r["id"] == sealed["id"]],
            [],
        )

    def test_superseded_claim_integrity_passes_authority_fails(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        # Convergence requires the successor claim version to exist before v1
        # can be SUPERSEDED.
        v2 = dict(sealed)
        v2["version"] = 2
        self.auth.store.record_rule(
            {
                "id": v2["id"],
                "version": v2["version"],
                "scope": {"domain": "calibrate", "record_type": "decision"},
                "claim": "superseding forecast v2",
                "evidence_refs": [evidence_ref(v2["id"], digest_hex(v2))],
            }
        )
        self.auth.store.transition(
            {
                "event": "SUPERSEDED",
                "id": sealed["id"],
                "version": sealed["version"],
                "superseded_by": 2,
                "approval_ref": sealed["id"],
                "actor": "alice",
                "timestamp": "2026-01-05T00:00:00Z",
            }
        )
        self.assertEqual(self.auth.state(sealed["id"], 1), "SUPERSEDED")
        self.assertTrue(self.auth.verify_integrity(sealed))
        self.assertFalse(self.auth.verify_anchor(sealed))

    def test_digest_mismatch_integrity_and_authority_fail(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        mutated = dict(sealed)
        mutated["probability"] = 0.99
        self.assertFalse(self.auth.verify_integrity(mutated))
        self.assertFalse(self.auth.verify_anchor(mutated))

    def test_missing_claim_integrity_and_authority_fail(self):
        sealed = self._build_record()
        # Sealed record is valid in isolation but has no Convergence claim.
        self.assertTrue(verify_digest(sealed))
        self.assertFalse(self.auth.verify_integrity(sealed))
        self.assertFalse(self.auth.verify_anchor(sealed))

    def test_authority_changes_after_prior_successful_check(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        self.assertTrue(self.auth.verify_anchor(sealed))
        counterevidence = evidence_ref("calibrate.evidence.counter-1", "00" * 32)
        self.auth.challenge(
            sealed["id"],
            1,
            counterevidence_ref=counterevidence,
            actor="bob",
            timestamp="2026-01-02T00:00:00Z",
        )
        # No local cache masks the transition.
        self.assertFalse(self.auth.verify_anchor(sealed))

    def test_challenge_followed_by_resolution_restores_authority(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        counterevidence = evidence_ref("calibrate.evidence.counter-1", "00" * 32)
        self.auth.challenge(
            sealed["id"],
            1,
            counterevidence_ref=counterevidence,
            actor="bob",
            timestamp="2026-01-02T00:00:00Z",
        )
        self.assertFalse(self.auth.verify_anchor(sealed))
        self.auth.resolve(
            sealed["id"],
            1,
            actor="alice",
            timestamp="2026-01-03T00:00:00Z",
        )
        self.assertEqual(self.auth.state(sealed["id"], 1), "ACTIVE")
        self.assertTrue(self.auth.verify_anchor(sealed))

    def test_applicability_exclusion_while_challenged(self):
        sealed = self._build_record()
        self.auth.commit_decision(sealed, actor="alice", timestamp="2026-01-01T00:00:00Z")
        counterevidence = evidence_ref("calibrate.evidence.counter-1", "00" * 32)
        self.auth.challenge(
            sealed["id"],
            1,
            counterevidence_ref=counterevidence,
            actor="bob",
            timestamp="2026-01-02T00:00:00Z",
        )
        active = self.auth.active_decisions()
        self.assertEqual(
            [r for r in active if r["id"] == sealed["id"]],
            [],
            "challenged decision must be excluded from applicability resolution",
        )
        # Integrity is unaffected by applicability exclusion.
        self.assertTrue(self.auth.verify_integrity(sealed))


if __name__ == "__main__":
    unittest.main()

