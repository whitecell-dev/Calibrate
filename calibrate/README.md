# CALIBRATE

CALIBRATE is a separate repo connected to Convergence. It owns domain records,
digesting, scoring, and read-only projections. Convergence (installed package)
owns claim versions and the AUTHORIZED / ACTIVE / CHALLENGE / SUPERSEDED
authority lifecycle. CALIBRATE never edits Convergence core, never hand-writes
`transitions.jsonl`, and never reimplements Convergence claim validation,
authority transitions, or applicability resolution.

## Layout

```
calibrate/
  pyproject.toml
  src/calibrate/   # records, canonical, authority, ingestion, scoring, portfolio
  records/         # canonical (authoritative): sweeps, decisions, evidence, resolutions
  projections/     # rebuildable, never authoritative
  tests/           # test_authority_anchor.py, test_scoring.py
```

`records/` is canonical; `projections/` is a rebuildable derived artifact and is
never authoritative.

## Dependency

`calibrate` depends on the `convergence` Python package (stdlib otherwise). It
consumes Convergence through its supported interface:
`convergence.claims.ensure_layout`, `AuthorityStore.record_rule`,
`AuthorityStore.transition`, `AuthorityStore.pending`, and
`convergence.applicability.resolve`.

## Three integrity properties

### 1. Record integrity
Every persistent domain record has a schema, validation rules, deterministic
canonical serialization, and a SHA3-256 digest:
`sha3-256:<hex>` over `json.dumps(payload, sort_keys=True,
separators=(",", ":"), ensure_ascii=False, allow_nan=False)` encoded UTF-8, no
trailing newline, with the `digest` field excluded before hashing. Committed
records are immutable; corrections create a new canonical version and a new
Convergence claim version with SUPERSEDED.

### 2. Authority integrity
Convergence owns the claim lifecycle. Evidence refs use the digest-pinned format
`artifact:<record_id>:sha3-256:<hex>`. `verify_anchor()` confirms a record's
digest matches the pinned Convergence evidence ref and that the claim holds
authority (AUTHORIZED or ACTIVE). Authorization is attribution (`approval_ref`)
only — it is not identity authentication and not a forecast-quality guarantee.

### 3. Repository integrity
Git review / branch protection trust is repository governance, **not** Convergence
behavior. Convergence enforces the shared file contract (`rules/`,
`transitions.jsonl`) only; it does not enforce Git immutability, branch
protection, or commit signing. A digest is not proof of authorship, identity, or
repository immutability. Git enforcement must be configured at repository
governance layer; it is not a substitute for Convergence authority, and
Convergence authority is not a substitute for Git enforcement.

## Tests

```
python3 -m unittest discover -s tests -q
```

## Non-goals (first implementation)

No browser-agent automation, no live Manifold writes/trading, no database, web
UI, social features, hiring marketplace, advanced attribution statistics, or
Convergence core changes. No hand-written transition JSONL. Projections and
Brier scores are never presented as authoritative claims.
