"""Portfolio hardening tests.

Covers: multiple forecasts on one market, multiple open challenges, decision
supersession / version continuity, fail-closed verification on missing or
corrupted records, projections are disposable (rebuild after deletion), and
unresolved vs resolved misses.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from calibrate.authority import CalibrateAuthority, verify_anchor
from calibrate.canonical import digest_hex
from calibrate.ingestion import load_manifold_fixture
from calibrate.portfolio import rebuild_projections
from calibrate.records import (
    make_decision_record,
    make_resolution_record,
    seal,
)


def _write_record(base: Path, record_type: str, record: dict) -> None:
    directory = {"decision": "decisions", "resolution": "resolutions"}[record_type]
    path = base / directory / record["id"] / f"v{record['version']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(record)), encoding="utf-8")


class TestPortfolioHardening(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-portfolio-"))
        self.root = self.tmp / ".convergence"
        self.base = self.tmp / "records"
        (self.base / "decisions").mkdir(parents=True)
        (self.base / "resolutions").mkdir(parents=True)
        self.auth = CalibrateAuthority(self.root)

    def _commit(self, record, actor="alice", ts="2026-01-01T00:00:00Z"):
        self.auth.commit_decision(record, actor=actor, timestamp=ts)
        _write_record(self.base, "decision", record)

    def test_multiple_forecasts_one_market(self):
        d1 = seal(make_decision_record("calibrate.decision.a", 1, operator_id="op1",
                                       market_id="mkt1", probability=0.8,
                                       commitment_timestamp="2026-01-01T00:00:00Z"))
        d2 = seal(make_decision_record("calibrate.decision.b", 1, operator_id="op1",
                                       market_id="mkt1", probability=0.3,
                                       commitment_timestamp="2026-01-02T00:00:00Z"))
        self._commit(d1)
        self._commit(d2)
        res = seal(make_resolution_record("calibrate.resolution.r1", 1, outcome="yes",
                                          resolved_at="2026-02-01T00:00:00Z",
                                          decided_by="sys", market_id="mkt1",
                                          decision_refs=["calibrate.decision.a",
                                                         "calibrate.decision.b"]))
        _write_record(self.base, "resolution", res)
        result = rebuild_projections(self.auth, records_dir=str(self.base),
                                     output_path=str(self.tmp / "proj.json"))
        self.assertEqual(result["operators"]["op1"]["forecasts"], 2)
        self.assertEqual(result["operators"]["op1"]["resolved"], 2)
        self.assertEqual(result["operators"]["op1"]["unresolved"], 0)

    def test_multiple_open_challenges_resolved(self):
        d = seal(make_decision_record("calibrate.decision.x", 1, operator_id="op1",
                                      market_id="mktx", probability=0.5,
                                      commitment_timestamp="2026-01-01T00:00:00Z"))
        self._commit(d)
        self.auth.challenge("calibrate.decision.x", 1,
                            counterevidence_ref="artifact:e1:sha3-256:" + "0" * 64,
                            actor="bob", timestamp="2026-01-02T00:00:00Z")
        self.auth.challenge("calibrate.decision.x", 1,
                            counterevidence_ref="artifact:e2:sha3-256:" + "1" * 64,
                            actor="carol", timestamp="2026-01-03T00:00:00Z")
        self.assertEqual(self.auth.state("calibrate.decision.x", 1), "SUSPECT")
        self.assertEqual(
            [r for r in self.auth.active_decisions() if r["id"] == "calibrate.decision.x"],
            [],
        )
        self.auth.resolve("calibrate.decision.x", 1, actor="alice",
                          timestamp="2026-01-04T00:00:00Z")
        self.assertEqual(self.auth.state("calibrate.decision.x", 1), "ACTIVE")
        self.assertTrue(verify_anchor(self.auth.store, d))

    def test_decision_supersession_version_continuity(self):
        v1 = seal(make_decision_record("calibrate.decision.s", 1, operator_id="op1",
                                       market_id="mkts", probability=0.4,
                                       commitment_timestamp="2026-01-01T00:00:00Z"))
        self._commit(v1)
        self.assertEqual(self.auth.state("calibrate.decision.s", 1), "ACTIVE")
        v2 = seal(make_decision_record("calibrate.decision.s", 2, operator_id="op1",
                                       market_id="mkts", probability=0.6,
                                       commitment_timestamp="2026-01-05T00:00:00Z"))
        # v1 holds authority, so v2 must be registered then v1 retired before v2 activates.
        self.auth.store.record_rule({"id": v2["id"], "version": v2["version"],
                                     "scope": {"domain": "calibrate", "record_type": "decision"},
                                     "claim": "superseded forecast v2",
                                     "evidence_refs": [f"artifact:{v2['id']}:sha3-256:{digest_hex(v2)}"]})
        _write_record(self.base, "decision", v2)
        self.auth.store.transition({"event": "SUPERSEDED", "id": "calibrate.decision.s",
                                    "version": 1, "superseded_by": 2,
                                    "approval_ref": "calibrate.decision.s", "actor": "alice",
                                    "timestamp": "2026-01-05T00:00:00Z"})
        self.auth.store.transition({"event": "AUTHORIZED", "id": "calibrate.decision.s",
                                    "version": 2, "approval_ref": "calibrate.decision.s",
                                    "actor": "alice", "timestamp": "2026-01-05T00:00:00Z"})
        self.auth.store.transition({"event": "ACTIVE", "id": "calibrate.decision.s",
                                    "version": 2, "actor": "alice",
                                    "timestamp": "2026-01-05T00:00:00Z"})
        self.assertEqual(self.auth.state("calibrate.decision.s", 1), "SUPERSEDED")
        self.assertEqual(self.auth.state("calibrate.decision.s", 2), "ACTIVE")
        # verify_anchor on superseded v1 fails (not AUTHORIZED/ACTIVE)
        self.assertFalse(verify_anchor(self.auth.store, v1))
        self.assertTrue(verify_anchor(self.auth.store, v2))

    def test_missing_or_corrupted_record_fail_closed(self):
        d = seal(make_decision_record("calibrate.decision.m", 1, operator_id="op1",
                                      market_id="mktm", probability=0.5,
                                      commitment_timestamp="2026-01-01T00:00:00Z"))
        self._commit(d)
        # valid record verifies
        self.assertTrue(verify_anchor(self.auth.store, d))
        # mutated record fails
        mutated = dict(d); mutated["probability"] = 0.9
        self.assertFalse(verify_anchor(self.auth.store, mutated))
        # unknown record (no claim) fails
        unknown = seal(make_decision_record("calibrate.decision.ghost", 1,
                                            operator_id="op1", market_id="mktg",
                                            probability=0.5,
                                            commitment_timestamp="2026-01-01T00:00:00Z"))
        self.assertFalse(verify_anchor(self.auth.store, unknown))

    def test_projections_disposable_rebuild_after_deletion(self):
        d = seal(make_decision_record("calibrate.decision.d", 1, operator_id="op1",
                                      market_id="mktd", probability=0.8,
                                      commitment_timestamp="2026-01-01T00:00:00Z"))
        self._commit(d)
        res = seal(make_resolution_record("calibrate.resolution.r2", 1, outcome="yes",
                                          resolved_at="2026-02-01T00:00:00Z",
                                          decided_by="sys", market_id="mktd",
                                          decision_refs=["calibrate.decision.d"]))
        _write_record(self.base, "resolution", res)
        proj_path = Path(self.tmp) / "projections" / "operator-performance.json"
        result1 = rebuild_projections(self.auth, records_dir=str(self.base),
                                      output_path=str(proj_path))
        self.assertTrue(proj_path.exists())
        # delete and rebuild from the same canonical records
        proj_path.unlink()
        result2 = rebuild_projections(self.auth, records_dir=str(self.base),
                                      output_path=str(proj_path))
        self.assertEqual(result1["operators"], result2["operators"])

    def test_unresolved_vs_resolved_misses(self):
        resolved_d = seal(make_decision_record("calibrate.decision.res", 1,
                                               operator_id="op1", market_id="mktr",
                                               probability=0.8,
                                               commitment_timestamp="2026-01-01T00:00:00Z"))
        unresolved_d = seal(make_decision_record("calibrate.decision.unres", 1,
                                                 operator_id="op1", market_id="mktu",
                                                 probability=0.8,
                                                 commitment_timestamp="2026-01-01T00:00:00Z"))
        self._commit(resolved_d)
        self._commit(unresolved_d)
        res = seal(make_resolution_record("calibrate.resolution.r3", 1, outcome="yes",
                                          resolved_at="2026-02-01T00:00:00Z",
                                          decided_by="sys", market_id="mktr",
                                          decision_refs=["calibrate.decision.res"]))
        _write_record(self.base, "resolution", res)
        result = rebuild_projections(self.auth, records_dir=str(self.base),
                                     output_path=str(self.tmp / "proj.json"))
        op = result["operators"]["op1"]
        self.assertEqual(op["forecasts"], 2)
        self.assertEqual(op["resolved"], 1)
        self.assertEqual(op["unresolved"], 1)
        self.assertIsNotNone(op["mean_brier"])


class TestManifoldFixture(unittest.TestCase):
    def test_public_fixture_to_resolution_record(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fixture.json"
            p.write_text(json.dumps({"market_id": "manifold-42", "outcome": "yes",
                                     "resolved_at": "2026-03-01T00:00:00Z"}),
                         encoding="utf-8")
            record = load_manifold_fixture(p)
            self.assertEqual(record["record_type"], "resolution")
            self.assertEqual(record["market_id"], "manifold-42")
            self.assertEqual(record["outcome"], "yes")
            self.assertTrue(record["digest"].startswith("sha3-256:"))


if __name__ == "__main__":
    unittest.main()
