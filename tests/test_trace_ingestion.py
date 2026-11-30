"""Trace fixture ingestion tests.

Covers Phase 2 scope:
- valid trace fixture ingestion
- missing trace id rejection
- invalid span id rejection
- invalid parent relationships (unknown parent, self-parent, cycle)
- optional metadata preservation
- original data preservation (fixture not mutated)
- sealed evidence record creation
- digest verification of evidence record and trace artifact
- corrupted artifact detection (fail-closed read)
- repeated ingestion behavior (idempotent overwrite)
- no authority lifecycle changes (no Convergence transitions)
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from calibrate.authority import CalibrateAuthority
from calibrate.canonical import digest_hex, verify_digest
from calibrate.ingestion import (
    ingest_trace_fixture,
    load_trace_fixture,
    normalize_trace,
)
from calibrate.storage import read_trace_artifact, write_trace_artifact


def _base_trace():
    return {
        "trace_id": "trace-abc-123",
        "session_id": "session-42",
        "source": "phoenix",
        "timestamps": {"start": "2026-01-01T00:00:00Z"},
        "spans": [
            {
                "span_id": "span-root",
                "name": "root",
                "type": "llm",
                "model": {"provider": "anthropic", "model": "claude-3"},
                "tools": [],
                "attributes": {"key": "value"},
                "timestamps": {"start": "2026-01-01T00:00:00Z"},
            },
            {
                "span_id": "span-child",
                "parent_span_id": "span-root",
                "name": "tool-call",
                "type": "tool",
                "tools": [{"name": "retriever", "args": {}}],
            },
        ],
    }


class TestTraceFixtureContract(unittest.TestCase):
    def test_valid_trace_normalized(self):
        trace = normalize_trace(_base_trace())
        self.assertEqual(trace["trace_id"], "trace-abc-123")
        self.assertEqual(trace["session_id"], "session-42")
        self.assertEqual(trace["source"], "phoenix")
        self.assertEqual(len(trace["spans"]), 2)
        self.assertEqual(trace["spans"][0]["span_id"], "span-root")
        self.assertEqual(trace["spans"][1]["parent_span_id"], "span-root")

    def test_minimal_trace_only_trace_id(self):
        trace = normalize_trace({"trace_id": "trace-min"})
        self.assertEqual(trace["trace_id"], "trace-min")
        self.assertIsNone(trace["session_id"])
        self.assertIsNone(trace["source"])
        self.assertIsNone(trace["timestamps"])
        self.assertEqual(trace["spans"], [])

    def test_missing_trace_id_rejected(self):
        with self.assertRaises(ValueError):
            normalize_trace({"session_id": "s"})

    def test_blank_trace_id_rejected(self):
        with self.assertRaises(ValueError):
            normalize_trace({"trace_id": "   "})

    def test_invalid_trace_id_characters_rejected(self):
        with self.assertRaises(ValueError):
            normalize_trace({"trace_id": "trace id with spaces"})

    def test_invalid_session_id_rejected(self):
        with self.assertRaises(ValueError):
            normalize_trace({"trace_id": "t1", "session_id": "bad/id"})

    def test_invalid_span_id_rejected(self):
        fixture = _base_trace()
        fixture["spans"][0]["span_id"] = "bad span"
        with self.assertRaises(ValueError):
            normalize_trace(fixture)

    def test_duplicate_span_id_rejected(self):
        fixture = _base_trace()
        fixture["spans"].append(dict(fixture["spans"][0]))
        with self.assertRaises(ValueError):
            normalize_trace(fixture)

    def test_self_parent_span_rejected(self):
        fixture = _base_trace()
        fixture["spans"][0]["parent_span_id"] = "span-root"
        with self.assertRaises(ValueError):
            normalize_trace(fixture)

    def test_unknown_parent_span_rejected(self):
        fixture = _base_trace()
        fixture["spans"][1]["parent_span_id"] = "span-missing"
        with self.assertRaises(ValueError):
            normalize_trace(fixture)

    def test_cycle_in_parent_relationships_rejected(self):
        fixture = {
            "trace_id": "t1",
            "spans": [
                {"span_id": "a", "parent_span_id": "b"},
                {"span_id": "b", "parent_span_id": "a"},
            ],
        }
        with self.assertRaises(ValueError):
            normalize_trace(fixture)

    def test_non_object_fixture_rejected(self):
        with self.assertRaises(ValueError):
            normalize_trace(["not", "an", "object"])

    def test_spans_must_be_list(self):
        with self.assertRaises(ValueError):
            normalize_trace({"trace_id": "t1", "spans": "not-a-list"})


class TestTraceLoader(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-trace-"))

    def _write_fixture(self, trace):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(trace), encoding="utf-8")
        return p

    def test_load_trace_fixture_returns_immutable_trace(self):
        p = self._write_fixture(_base_trace())
        trace = load_trace_fixture(p)
        self.assertEqual(trace["trace_id"], "trace-abc-123")
        # Immutable mapping proxy.
        with self.assertRaises(TypeError):
            trace["trace_id"] = "changed"

    def test_load_trace_fixture_rejects_invalid_fixture(self):
        p = self._write_fixture({"session_id": "s"})  # no trace_id
        with self.assertRaises(ValueError):
            load_trace_fixture(p)

    def test_original_fixture_not_mutated(self):
        fixture = _base_trace()
        before = copy.deepcopy(fixture)
        normalize_trace(fixture)
        self.assertEqual(fixture, before)

    def test_optional_metadata_preserved(self):
        fixture = _base_trace()
        trace = normalize_trace(fixture)
        self.assertEqual(trace["spans"][0]["model"], {"provider": "anthropic", "model": "claude-3"})
        self.assertEqual(trace["spans"][0]["attributes"], {"key": "value"})
        self.assertEqual(trace["spans"][1]["tools"], [{"name": "retriever", "args": {}}])
        self.assertEqual(trace["timestamps"], {"start": "2026-01-01T00:00:00Z"})

    def test_missing_optional_metadata_not_manufactured(self):
        trace = normalize_trace({"trace_id": "t1"})
        self.assertIsNone(trace["source"])
        self.assertIsNone(trace["session_id"])
        for span in trace["spans"]:
            self.assertNotIn("parent_span_id", span)


class TestTraceEvidenceIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-trace-evidence-"))
        self.records = self.tmp / "records"

    def test_ingest_creates_evidence_record_and_artifact(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        sealed, artifact_path = ingest_trace_fixture(p, records_dir=str(self.records))

        # Evidence record is sealed and valid.
        self.assertTrue(sealed["digest"].startswith("sha3-256:"))
        self.assertTrue(verify_digest(sealed))
        self.assertEqual(sealed["record_type"], "evidence")
        self.assertEqual(sealed["id"], "calibrate.evidence.trace-trace-abc-123")
        self.assertIn("trace:trace-abc-123:sha3-256:", sealed["artifact_ref"])

        # Trace artifact exists and matches the imported trace.
        self.assertTrue(artifact_path.exists())
        artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
        self.assertEqual(artifact["trace_id"], "trace-abc-123")
        self.assertEqual(len(artifact["spans"]), 2)

    def test_evidence_record_digest_pins_trace_artifact(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        trace = load_trace_fixture(p)
        sealed, _ = ingest_trace_fixture(p, records_dir=str(self.records))
        trace_digest_value = digest_hex(dict(trace))
        self.assertTrue(sealed["artifact_ref"].endswith(trace_digest_value))

    def test_persisted_evidence_record_passes_digest_verification(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        sealed, _ = ingest_trace_fixture(p, records_dir=str(self.records))
        from calibrate.storage import read_record

        loaded = read_record(self.records, "evidence", sealed["id"], sealed["version"])
        self.assertIsNotNone(loaded)
        self.assertTrue(verify_digest(loaded))
        self.assertEqual(loaded["digest"], sealed["digest"])

    def test_corrupted_artifact_detected_fail_closed(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        _, artifact_path = ingest_trace_fixture(p, records_dir=str(self.records))
        # Corrupt the artifact on disk.
        artifact_path.write_text("{ not valid json", encoding="utf-8")
        self.assertIsNone(read_trace_artifact(self.records, "trace-abc-123", 1))

    def test_read_trace_artifact_missing_returns_none(self):
        self.assertIsNone(read_trace_artifact(self.records, "trace-missing", 1))

    def test_repeated_ingestion_is_idempotent(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        sealed1, path1 = ingest_trace_fixture(p, records_dir=str(self.records))
        sealed2, path2 = ingest_trace_fixture(p, records_dir=str(self.records))
        self.assertEqual(path1, path2)
        self.assertEqual(sealed1["digest"], sealed2["digest"])
        self.assertEqual(sealed1["artifact_ref"], sealed2["artifact_ref"])

    def test_custom_evidence_id_supported(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        sealed, _ = ingest_trace_fixture(
            p, records_dir=str(self.records), evidence_id="calibrate.evidence.custom-1"
        )
        self.assertEqual(sealed["id"], "calibrate.evidence.custom-1")

    def test_no_authority_lifecycle_changes(self):
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(_base_trace()), encoding="utf-8")
        root = self.tmp / ".convergence"
        auth = CalibrateAuthority(root)
        # No claims should exist before ingestion.
        self.assertEqual(auth.store.rules, [])
        self.assertEqual(auth.store.pending, {})
        ingest_trace_fixture(p, records_dir=str(self.records))
        # Ingestion must not register any Convergence claim or transition.
        self.assertEqual(auth.store.rules, [])
        self.assertEqual(auth.store.pending, {})

    def test_source_provenance_preserved(self):
        fixture = _base_trace()
        fixture["source"] = "opentelemetry"
        p = self.tmp / "trace.json"
        p.write_text(json.dumps(fixture), encoding="utf-8")
        sealed, _ = ingest_trace_fixture(p, records_dir=str(self.records))
        self.assertIn("opentelemetry", sealed["description"])


if __name__ == "__main__":
    unittest.main()
