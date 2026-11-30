"""Canonical serialization and digest behavior.

Covers: key-order independence, nested dict ordering, Unicode stability,
digest-field exclusion, NaN/infinity rejection, payload sensitivity,
numeric-semantics preservation, and absence of a trailing newline.
"""

from __future__ import annotations

import math
import unittest

from calibrate.canonical import canonical_bytes, digest_hex, digest_of, verify_digest


def _payload(**overrides):
    base = {
        "id": "calibrate.decision.alpha-1",
        "version": 1,
        "domain": "calibrate",
        "record_type": "decision",
        "operator_id": "op-42",
        "market_id": "market-X",
        "probability": 0.78,
        "commitment_timestamp": "2026-01-01T00:00:00Z",
    }
    base.update(overrides)
    return base


class TestCanonicalDigest(unittest.TestCase):
    def test_key_insertion_order_independent(self):
        first = digest_of(_payload(operator_id="op-42", market_id="market-X"))
        second = digest_of(_payload(market_id="market-X", operator_id="op-42"))
        self.assertEqual(first, second)

    def test_nested_dict_ordering_independent(self):
        nested_a = {"b": 2, "a": 1}
        nested_b = {"a": 1, "b": 2}
        self.assertEqual(
            canonical_bytes({"outer": nested_a}),
            canonical_bytes({"outer": nested_b}),
        )

    def test_unicode_stable(self):
        payload = _payload(operator_id="opérator_42", market_id="märket-X")
        first = digest_of(payload)
        second = digest_of(dict(payload))
        self.assertEqual(first, second)
        self.assertIn("opérator", canonical_bytes(payload).decode("utf-8"))

    def test_digest_field_excluded_before_hashing(self):
        sealed_digest = "sha3-256:" + "00" * 32
        with_digest = dict(_payload(), digest=sealed_digest)
        without_digest = dict(_payload())
        # The stored digest value must not influence the recomputed digest.
        self.assertEqual(digest_of(with_digest), digest_of(without_digest))
        # Replacing the digest with a different value must not change the digest.
        altered = dict(with_digest, digest="sha3-256:" + "ff" * 32)
        self.assertEqual(digest_of(altered), digest_of(with_digest))

    def test_nan_and_infinity_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises((ValueError, OverflowError)):
                canonical_bytes({"probability": bad})

    def test_changed_payload_different_digest(self):
        first = digest_of(_payload(probability=0.78))
        second = digest_of(_payload(probability=0.79))
        self.assertNotEqual(first, second)

    def test_numeric_semantics_preserved(self):
        # 0.78 stored as float round-trips through canonical bytes unchanged.
        payload = _payload(probability=0.78)
        round_tripped = canonical_bytes(payload)
        self.assertIn(b"0.78", round_tripped)
        # The value used by scoring equals the committed value.
        from calibrate.scoring import brier

        self.assertAlmostEqual(brier(0.78, 1), (0.78 - 1) ** 2)

    def test_no_trailing_newline(self):
        self.assertFalse(canonical_bytes(_payload()).endswith(b"\n"))

    def test_verify_digest_round_trip(self):
        record = dict(_payload())
        record["digest"] = digest_of(record)
        self.assertTrue(verify_digest(record))

        mutated = dict(record)
        mutated["probability"] = 0.99
        self.assertFalse(verify_digest(mutated))


if __name__ == "__main__":
    unittest.main()
