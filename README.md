# CALIBRATE

**CALIBRATE makes human judgment visible.**

It captures how someone works with AI agents: what an agent proposed, what the person independently investigated or verified, what they decided, and what happened afterward.

The result is an evidence-backed decision history that can accumulate across tools and domains, and can eventually be shared selectively.

A portfolio shows what someone produced. CALIBRATE aims to show the decisions behind what they produced.

## What CALIBRATE records

The core unit is a **human-agent decision episode**: a meaningful decision made by a person while working with an AI system.

A decision episode captures:

1. **Context** — What needed to be figured out?
2. **Agent contribution** — What did the agent discover, recommend, propose, or get wrong?
3. **Human contribution** — What did the person independently investigate, question, verify, or change?
4. **Decision** — What did the person commit to?
5. **Evidence** — What information and sources supported the decision?
6. **Outcome** — What happened afterward?
7. **Evaluation** — What can the outcome and available evidence tell us about the decision?

Human action and the basis for that action are separate dimensions.

For example, a person can accept an agent recommendation after independently verifying it, reject it without verifying its underlying claims, or modify it using additional evidence.

CALIBRATE should preserve those distinctions rather than reduce human involvement to a single approval or override label.

### Decision quality is not the same as outcome quality

A good decision can produce a bad outcome. A poor decision can produce a favorable outcome by chance.

CALIBRATE therefore distinguishes:

- **Decision quality:** Whether the choice was reasonable given the information available at the time.
- **Outcome quality:** What happened afterward.
- **Reasoning and evidence quality:** Whether the decision was supported by relevant investigation and evidence.
- **Calibration:** Whether confidence levels correspond to observed frequencies across repeated probabilistic decisions.

Evaluation methods are domain-specific. Brier scores are appropriate for probabilistic forecasts, not a universal measure of professional judgment.

CALIBRATE is designed to make evidence available for evaluating judgment. It does not automatically certify competence, honesty, or professional quality.

## Why not just use an observability platform?

Agent observability systems capture what agents do, how they perform, and how human feedback can improve them.

For example, Arize's documented human-review workflows use human annotations as reference labels for agent evaluation. Its context-graph demonstration captures reviewer disagreements and uses them to improve agent behavior.

CALIBRATE starts from a different question:

**What did the human decide, what did they verify, and how did that decision hold up against evidence and outcomes?**

The distinction is not that observability platforms cannot capture overrides, reasoning, or outcomes. They can. The distinction is the primary object being preserved and evaluated.

CALIBRATE is designed around the individual's accumulated decision history, rather than an organization's observability workspace.

Observability platforms can be evidence sources. CALIBRATE should not rebuild their tracing and monitoring infrastructure.

See [docs/why-not-arize.md](docs/why-not-arize.md) for the research and comparison.

## Architecture and ownership

CALIBRATE is a separate repository and package connected to Convergence.

The boundary is deliberate:

| Responsibility | Owner |
|---|---|
| Domain decision records | CALIBRATE |
| Canonical serialization and record digests | CALIBRATE |
| Domain-specific scoring | CALIBRATE |
| Rebuildable performance and portfolio projections | CALIBRATE |
| Claim versions and authority lifecycle | Convergence |
| Authority transitions and applicability resolution | Convergence |
| Repository review and branch protection | Git hosting / repository governance |

CALIBRATE consumes Convergence through its supported interface. It does not modify Convergence core, reimplement its claim validation or applicability resolution, or write its transition history directly.

### Convergence interface

The current integration uses the supported programmatic interface:

- `convergence.claims.ensure_layout`
- `AuthorityStore.record_rule`
- `AuthorityStore.transition`
- `AuthorityStore.pending`
- `convergence.applicability.resolve`

Authority operations are centralized in `src/calibrate/authority.py`.

CALIBRATE must never hand-write `transitions.jsonl` or construct its own substitute for Convergence's authority machinery.

The Convergence claim contract remains the fixed five-field structure:

- `id`
- `version`
- `scope`
- `claim`
- `evidence_refs`

CALIBRATE-specific relationships and domain metadata belong in CALIBRATE records, not in an expanded Convergence claim schema.

## Integrity and authority

CALIBRATE distinguishes three integrity boundaries.

### 1. Record integrity

Persistent domain records have schemas, validation rules, deterministic canonical serialization, and a SHA3-256 digest.

Canonical serialization:

```python
json.dumps(
    payload,
    sort_keys=True,
    separators=(",", ":"),
    ensure_ascii=False,
    allow_nan=False,
).encode("utf-8")
```

The digest field is excluded from the payload before hashing. The resulting UTF-8 byte sequence has no trailing newline.

Digest format:

```text
sha3-256:<hex>
```

Convergence evidence references use:

```text
artifact:<record_id>:sha3-256:<hex>
```

### Numeric representation

Probabilities and other numeric fields are serialized as JSON numbers using Python's
`float` representation:

- Booleans are rejected (a boolean is not a probability).
- Decision probabilities are range-checked to `[0, 1]`.
- `NaN` and `±Infinity` are rejected by the canonical serializer
  (`allow_nan=False`), so they can never be persisted.
- Canonical bytes preserve numeric semantics: `0.78` round-trips as `b"0.78"`,
  and scoring uses the committed float value directly.

This keeps the numeric representation deterministic and avoids silent precision
surprises across serialization boundaries.

Committed records are not edited in place. Corrections create new canonical versions and corresponding Convergence claim versions.

### 2. Authority integrity

Convergence owns the claim lifecycle and determines whether a claim is currently authorized and applicable.

CALIBRATE must distinguish two verification questions:

**Record integrity:** Does the available record content match its canonical digest and pinned evidence reference?

**Current authority:** Does the corresponding Convergence claim currently hold the required authority?

These are not interchangeable.

A superseded record can remain historically intact even though it is no longer the current authoritative version. A challenged record can retain its original digest while being excluded from active use.

Authorization metadata such as `approval_ref` is attribution. It does not independently authenticate a person's identity or prove that the person made the decision.

### 3. Repository integrity

Git review, branch protection, access controls, and commit signing belong to repository governance.

Convergence does not enforce Git immutability, branch protection, or commit signing.

Git enforcement is not a substitute for Convergence authority, and Convergence authority is not a substitute for Git enforcement.

### What the digest does not prove

A digest establishes integrity relative to committed content. It does not independently establish:

- Who authored or approved the record.
- The real-world identity of the person involved.
- A trusted wall-clock creation time.
- That the claims or evidence in the record are true.
- That the decision was good.
- That the record was committed before its outcome.

A timestamp supplied by the record writer is not independently trusted time.

A stronger temporal guarantee would require an external timestamping or witnessing mechanism.

## Records and projections

The repository separates canonical records from derived outputs.

```text
calibrate/
  pyproject.toml
  src/
    calibrate/
      __init__.py
      canonical.py
      records.py
      authority.py
      ingestion.py
      scoring.py
      portfolio.py
  records/
    sweeps/
    decisions/
    evidence/
    resolutions/
  projections/
  tests/
  docs/
    why-not-arize.md
    design-notes.md
```

The exact source layout may evolve, but the ownership boundary must not.

**`records/` is canonical.**

Canonical records are the source material for verification, authority anchoring, and derived calculations.

**`projections/` is rebuildable.**

Portfolio summaries, performance statistics, and other derived views are not authoritative records. They must be reproducible from canonical records and their applicable outcomes.

If a projection is missing or stale, it should be possible to rebuild it without treating the previous projection as a source of truth.

Brier scores and other derived performance metrics belong in the scoring and projection layers, not in Convergence authority claims.

## Scoring

Scoring is isolated from authority management.

The scoring layer receives a committed decision and an applicable resolved outcome. It returns a domain-specific evaluation without changing canonical records or performing Convergence transitions.

For probabilistic forecasts, the Brier score is:

\[
BS = \frac{1}{N}\sum_{i=1}^{N}(p_i-o_i)^2
\]

where \(p_i\) is the committed probability and \(o_i\) is the resolved binary outcome.

Brier Skill Score compares a model against a reference baseline:

\[
BSS = 1-\frac{BS_{\text{model}}}{BS_{\text{baseline}}}
\]

When the baseline Brier score is zero, BSS is undefined. It must not silently return zero.

Missing or unresolved outcomes are not scored as incorrect forecasts.

Multiple decisions may refer to the same eventual market outcome. Each decision remains a separate episode with its own commitment and evaluation.

## Ingestion and external evidence

CALIBRATE can consume evidence from external agent and observability systems, including platforms such as Arize and Langfuse.

An imported trace is evidence, not automatically an authoritative decision record.

The intended boundary is:

- CALIBRATE captures the human decision.
- External platforms provide supporting traces and artifacts.
- Convergence governs the canonical record's authority history.
- Domain-specific evaluators process outcomes when they become available.

Sealing a record only after importing a trace establishes integrity from ingestion onward. It does not establish that the original decision was preserved before the outcome.

Ingestion must not authorize a record by itself. Candidate creation and authority approval are separate operations.

## Quickstart

Install the package and run the test suite:

```bash
pip install -e .
python3 -m unittest discover -s tests -q
```

The current implementation uses the Convergence Python package and the Python standard library otherwise.

The Convergence dependency must be pinned to an inspected release or commit in the project dependency configuration. Do not assume that any future version preserves the authority semantics CALIBRATE relies on.

See `src/calibrate/` for the canonical record, digest, authority, scoring, and portfolio paths.

## Non-goals of the first implementation

The initial implementation does not provide:

- Browser-agent automation.
- Live Manifold writes or trading.
- A database-backed service.
- A web application.
- Social features or a hiring marketplace.
- Universal human-competence scoring.
- Automatic identity authentication.
- Independent trusted timestamping.
- A replacement for agent observability platforms.
- Changes to Convergence core.

The initial implementation focuses on canonical decision records, integrity verification, governed authority, domain-specific scoring, and rebuildable projections.

## Design principle

**AI makes producing work easier. CALIBRATE makes the judgment behind that work visible.**
