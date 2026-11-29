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
from calibrate.canonical import digest_hex, evidence_ref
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


if __name__ == "__main__":
    unittest.main()
