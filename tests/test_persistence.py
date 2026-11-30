"""Persistence hardening: atomic writes, record directory structure, corrupted and historical records.

Covers Phase 1 stabilization items:
- atomic persistence for records and projections (no torn/partial writes visible to readers)
- enforced documented record directory structure (records/<type>/<id>/v<version>.json)
- fail-closed reads of corrupted records
- historical record integrity (digest stays valid independent of authority state)
- failed writes leave no partial file behind
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from calibrate.canonical import digest_of, verify_digest
from calibrate.records import (
    make_decision_record,
    make_resolution_record,
    seal,
)
from calibrate.storage import (
    DIRECTORY_BY_TYPE,
    RECORD_TYPES,
    atomic_write_text,
    enforce_structure,
    ensure_structure,
    read_record,
    record_path,
    serialize_record,
    write_record,
)

RECORD_TYPE_DIRS = set(DIRECTORY_BY_TYPE.values())


def _sealed_decision(
    record_id="calibrate.decision.alpha-1",
    version=1,
    probability=0.78,
):
    return seal(
        make_decision_record(
            record_id=record_id,
            version=version,
            operator_id="op-42",
            market_id="market-X",
            probability=probability,
            commitment_timestamp="2026-01-01T00:00:00Z",
        )
    )


def _write_raw(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class TestAtomicWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-persist-atomic-"))
        self.records = self.tmp / "records"
        ensure_structure(self.records)

    def test_write_then_read_round_trip(self):
        record = _sealed_decision()
        path = write_record(self.records, record)
        self.assertTrue(path.exists())
        self.assertEqual(path, record_path(self.records, "decision", record["id"], 1))
        loaded = read_record(self.records, "decision", record["id"], 1)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["digest"], record["digest"])
        self.assertEqual(loaded["probability"], record["probability"])
        self.assertEqual(loaded["operator_id"], "op-42")

    def test_atomic_write_leaves_no_temp_file(self):
        target = self.tmp / "out.json"
        atomic_write_text(target, '{"a": 1}')
        self.assertTrue(target.exists())
        leftovers = [
            p
            for p in target.parent.iterdir()
            if p.name.startswith(".calibrate-tmp-")
        ]
        self.assertEqual(leftovers, [])

    def test_failed_write_leaves_target_untouched(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("not a directory")
        target = blocker / "sub" / "out.json"
        with self.assertRaises(OSError):
            atomic_write_text(target, '{"replacement": true}')
        self.assertFalse(target.exists())

    def test_serialize_record_is_compact_canonical_json(self):
        record = _sealed_decision()
        text = serialize_record(record)
        self.assertTrue(text.endswith("\n"))
        self.assertNotIn(" ", text)
        parsed = json.loads(text)
        self.assertEqual(parsed["digest"], record["digest"])
        # Reserializing is stable.
        self.assertEqual(serialize_record(json.loads(text)), text)

    def test_write_record_creates_nested_directories(self):
        record = _sealed_decision(record_id="calibrate.decision.deep", version=3)
        path = write_record(self.records, record)
        expected = self.records / "decisions" / "calibrate.decision.deep" / "v3.json"
        self.assertEqual(path, expected)
        self.assertTrue(path.exists())

    def test_write_record_rejects_unsealed_record(self):
        unsealed = make_decision_record(
            record_id="calibrate.decision.unsealed",
            version=1,
            operator_id="op-42",
            market_id="market-X",
            probability=0.5,
            commitment_timestamp="2026-01-01T00:00:00Z",
        )
        with self.assertRaises(ValueError):
            write_record(self.records, unsealed)

    def test_write_record_rejects_tampered_record(self):
        record = _sealed_decision()
        tampered = dict(record)
        tampered["probability"] = 0.99  # digest no longer matches content
        with self.assertRaises(ValueError):
            write_record(self.records, tampered)


class TestCorruptedRecords(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-persist-corrupt-"))
        self.records = self.tmp / "records"
        ensure_structure(self.records)
        self.record = _sealed_decision()
        self.path = record_path(
            self.records, "decision", self.record["id"], self.record["version"]
        )

    def test_missing_record_returns_none(self):
        self.assertIsNone(
            read_record(self.records, "decision", "calibrate.decision.does-not-exist", 1)
        )

    def test_corrupted_json_returns_none(self):
        _write_raw(self.path, "{ not valid json !!!")
        self.assertIsNone(read_record(self.records, "decision", self.record["id"], 1))

    def test_valid_json_bad_digest_returns_none(self):
        bad = dict(self.record)
        bad["probability"] = 0.5  # stored digest no longer matches
        _write_raw(self.path, json.dumps(bad))
        self.assertIsNone(read_record(self.records, "decision", self.record["id"], 1))

    def test_corrupted_record_is_not_returned_as_valid_fail_closed(self):
        _write_raw(self.path, "{ not valid json !!!")
        loaded = read_record(self.records, "decision", self.record["id"], 1)
        self.assertIsNone(loaded)
        # The original sealed record is still recoverable if re-written.
        write_record(self.records, self.record)
        self.assertTrue(verify_digest(read_record(self.records, "decision", self.record["id"], 1)))


class TestDirectoryStructure(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-persist-struct-"))
        self.records = self.tmp / "records"

    def test_ensure_structure_creates_all_type_directories(self):
        ensure_structure(self.records)
        for record_type in RECORD_TYPES:
            self.assertTrue(
                (self.records / DIRECTORY_BY_TYPE[record_type]).is_dir()
            )

    def test_enforce_structure_passes_on_clean_layout(self):
        ensure_structure(self.records)
        write_record(self.records, _sealed_decision())
        # Should not raise.
        enforce_structure(self.records)

    def test_enforce_structure_rejects_unexpected_directory(self):
        ensure_structure(self.records)
        (self.records / "drafts").mkdir()
        with self.assertRaises(ValueError):
            enforce_structure(self.records)

    def test_enforce_structure_rejects_file_at_root(self):
        ensure_structure(self.records)
        (self.records / "notes.txt").write_text("hello")
        with self.assertRaises(ValueError):
            enforce_structure(self.records)

    def test_record_path_template_matches_documentation(self):
        path = record_path(self.records, "resolution", "calibrate.resolution.r1", 2)
        self.assertEqual(str(path), str(self.records / "resolutions" / "calibrate.resolution.r1" / "v2.json"))


class TestHistoricalIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="calibrate-persist-hist-"))
        self.records = self.tmp / "records"
        ensure_structure(self.records)

    def test_superseded_historical_record_keeps_valid_digest(self):
        v1 = _sealed_decision(record_id="calibrate.decision.s", version=1)
        v2 = _sealed_decision(record_id="calibrate.decision.s", version=2, probability=0.6)
        write_record(self.records, v1)
        write_record(self.records, v2)
        # Both versions remain on disk with valid digests; neither is erased.
        loaded_v1 = read_record(self.records, "decision", "calibrate.decision.s", 1)
        loaded_v2 = read_record(self.records, "decision", "calibrate.decision.s", 2)
        self.assertIsNotNone(loaded_v1)
        self.assertIsNotNone(loaded_v2)
        self.assertTrue(verify_digest(loaded_v1))
        self.assertTrue(verify_digest(loaded_v2))
        self.assertNotEqual(loaded_v1["digest"], loaded_v2["digest"])

    def test_digest_survives_round_trip_through_disk(self):
        record = _sealed_decision()
        write_record(self.records, record)
        loaded = read_record(self.records, "decision", record["id"], 1)
        self.assertIsNotNone(loaded)
        self.assertEqual(digest_of(loaded), record["digest"])
        self.assertTrue(verify_digest(loaded))


if __name__ == "__main__":
    unittest.main()
