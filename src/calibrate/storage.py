"""Atomic, structure-enforced persistence for CALIBRATE canonical records.

Canonical records live under ``records/<type>/<id>/v<version>.json``. Projections
live under ``projections/``. Both are written atomically: the payload is
serialized to a temp file in the same target directory, fsynced, then moved into
place with ``os.replace``. A torn write or crash never leaves a partially-written
record visible to readers, and a failed write leaves no stale partial file behind.

``records/`` may contain only the four record-type subdirectories
(``decisions``, ``sweeps``, ``evidence``, ``resolutions``) plus nested record
content. Any other top-level entry is a structural violation.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from types import MappingProxyType

from .canonical import verify_digest
from .records import validate_record

DIRECTORY_BY_TYPE = {
    "decision": "decisions",
    "sweep": "sweeps",
    "evidence": "evidence",
    "resolution": "resolutions",
}

RECORD_TYPES = frozenset(DIRECTORY_BY_TYPE)

RECORD_PATH_TEMPLATE = "{record_id}/v{version}.json"

TRACE_ARTIFACT_DIR_PREFIX = "trace."


def trace_artifact_path(
    records_dir: str | Path,
    trace_id: str,
    version: int,
) -> Path:
    """Return the on-disk path for an imported trace artifact.

    Trace artifacts are imported external data, not CALIBRATE canonical records,
    so they live under a ``trace.<trace_id>`` directory inside ``records/evidence/``
    that cannot collide with evidence record ids (which use the
    ``calibrate.evidence.<name>`` prefix).
    """
    return record_dir(records_dir, "evidence") / f"{TRACE_ARTIFACT_DIR_PREFIX}{trace_id}/v{version}.json"


def write_trace_artifact(
    records_dir: str | Path,
    trace_id: str,
    version: int,
    payload: MappingProxyType | dict,
) -> Path:
    """Atomically persist a trace artifact as canonical JSON.

    Returns the written path. Uses :func:`atomic_write_text` so a torn write
    never leaves a partially-visible artifact.
    """
    path = trace_artifact_path(records_dir, trace_id, version)
    text = (
        json.dumps(
            dict(payload),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        + "\n"
    )
    atomic_write_text(path, text)
    return path


def read_trace_artifact(
    records_dir: str | Path, trace_id: str, version: int
) -> dict | None:
    """Load a trace artifact by trace id and version.

    Returns ``None`` if the file is missing, unreadable, or invalid JSON
    (fail-closed: a corrupted artifact is not returned as valid).
    """
    path = trace_artifact_path(records_dir, trace_id, version)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def record_dir(records_dir: str | Path, record_type: str) -> Path:
    """Return the directory for a record type, validating the type first."""
    if record_type not in RECORD_TYPES:
        raise ValueError(f"unknown record type: {record_type!r}")
    return Path(records_dir) / DIRECTORY_BY_TYPE[record_type]


def record_path(
    records_dir: str | Path,
    record_type: str,
    record_id: str,
    version: int,
) -> Path:
    """Return the canonical on-disk path for a record version."""
    return record_dir(records_dir, record_type) / f"{record_id}/v{version}.json"


def ensure_structure(records_dir: str | Path = "records") -> None:
    """Create the canonical record subdirectories if missing."""
    base = Path(records_dir)
    base.mkdir(parents=True, exist_ok=True)
    for record_type in RECORD_TYPES:
        record_dir(base, record_type).mkdir(parents=True, exist_ok=True)


def enforce_structure(records_dir: str | Path = "records") -> None:
    """Enforce the documented record directory structure.

    ``records/`` may contain only the four record-type subdirectories. Any other
    top-level directory, or any file at the ``records/`` root, raises
    ``ValueError``. Missing directories are not created here; use
    :func:`ensure_structure` for that.
    """
    base = Path(records_dir)
    if not base.exists():
        return
    allowed = set(DIRECTORY_BY_TYPE.values())
    for entry in base.iterdir():
        if entry.is_dir() and entry.name not in allowed:
            raise ValueError(
                "unexpected directory in records/: "
                f"{entry.name!r} (allowed: {sorted(allowed)})"
            )
        if entry.is_file() or entry.is_symlink():
            raise ValueError(
                "unexpected entry at records/ root: "
                f"{entry.name!r} (records must live under "
                "records/<type>/<id>/v<version>.json)"
            )


def atomic_write_text(path: str | Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically.

    Serializes to a temp file in the same directory as the target, fsyncs, then
    ``os.replace``s it into place. On any failure the temp file is removed and
    the target is left untouched.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=".calibrate-tmp-", suffix=".json"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def serialize_record(record: MappingProxyType | dict) -> str:
    """Serialize a record to canonical, compact JSON with a trailing newline."""
    return (
        json.dumps(
            dict(record),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        + "\n"
    )


def write_record(records_dir: str | Path, record: MappingProxyType | dict) -> Path:
    """Validate, integrity-check, and atomically persist a sealed record.

    The record must already be sealed (carry a valid digest) and pass schema
    validation. Returns the written path. Raises ``ValueError`` if the record is
    invalid or unsealed; the target file is never created on failure.
    """
    validate_record(record)
    if not verify_digest(record):
        raise ValueError("record must be sealed (valid digest) before persisting")
    record_type = record["record_type"]
    version = record["version"]
    path = record_path(records_dir, record_type, record["id"], version)
    atomic_write_text(path, serialize_record(record))
    return path


def read_record(
    records_dir: str | Path, record_type: str, record_id: str, version: int
) -> dict | None:
    """Load a sealed record by type, id, and version.

    Returns ``None`` if the file is missing, unreadable, or fails its digest
    check (fail-closed: a corrupted record is not returned as valid).
    """
    path = record_path(records_dir, record_type, record_id, version)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not verify_digest(record):
        return None
    return record
