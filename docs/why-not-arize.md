# Why not Arize?

**Arize evaluates agents through human feedback. CALIBRATE evaluates human judgment exercised through agents.**

That's the central distinction.

Arize asks: "How well does the agent perform against human review?"

CALIBRATE asks: "How well did the human make this decision, given the evidence available and what happened afterward?"

Both systems can capture human-agent interactions. Both can preserve reasoning, overrides, and supporting evidence. The difference is what the record is ultimately designed to measure, preserve, and make portable.

## What Arize actually does

Arize's documented human-review workflows use annotations on traces, spans, sessions, datasets, and experiment results. Human annotations become ground truth against which evaluations are measured.

Its context-graph demonstration makes the orientation especially clear: capture human disagreements with an agent, extract patterns, and improve the agent's ability to match the reviewer.

This is useful agent-improvement infrastructure.

It is not the same thing as an individual's portable decision history.

## What CALIBRATE adds

1. **Human decision evaluation.** CALIBRATE preserves the human's decision and evaluates it against subsequent evidence and outcomes. Forecasting can use Brier scores and calibration. Other domains require their own evaluation methods. There is no universal competence score.

2. **Canonical record integrity.** CALIBRATE uses deterministic canonical serialization and SHA3-256 digests, with corrections represented as new versions. In the Arize documentation reviewed, we found no equivalent content-digest or hash-chain guarantee for traces and annotations.

3. **Individual portability.** CALIBRATE is designed around an individual's accumulated decision history across tools and organizations, rather than an organization's observability workspace.

4. **Explicit verification semantics.** CALIBRATE distinguishes accepting an agent recommendation from independently verifying it. These are different actions and different kinds of evidence.

5. **Long-lived outcome resolution.** CALIBRATE is designed to preserve decisions whose outcomes may take months to arrive. Arize's documented batch span-annotation endpoint has a 31-day lookup window for spans and traces, and a seven-day window for sessions.

## What we don't claim

- We don't claim Arize cannot capture overrides, reasoning, or outcomes. It can.
- We don't claim Arize cannot export data. It supports REST, CLI, and organization-level data export.
- We don't claim every Arize record is mutable or deletable through every interface. The documented APIs support annotation upserts and permanent span deletion.
- We don't claim Convergence independently proves identity, authorship, trusted wall-clock time, truth, or decision quality.

The distinction is one of purpose and architecture, not a claim that Arize lacks every feature CALIBRATE needs.

## Design implications

**1. Capture the decision at decision time.**

CALIBRATE should capture the human's commitment when it happens, not wait until an observability platform exports a trace.

Arize, Langfuse, and similar platforms become evidence sources. Their trace IDs and artifacts can be referenced by the canonical CALIBRATE decision record.

Sealing a record only after importing a trace establishes integrity from ingest onward. It does not establish that the original decision was preserved before the outcome.

**2. Separate integrity from availability and disclosure.**

Sensitive payloads may need to be deleted or redacted. A digest can preserve a commitment to the original content, but it cannot reconstruct deleted content or independently establish when that commitment was made.

CALIBRATE must distinguish record integrity, content availability, disclosure permissions, and authority status.

**3. Preserve the human-agent distinction.**

The decision record must distinguish:
- What the agent proposed.
- What the human accepted, modified, rejected, or overruled.
- What the human independently verified.
- What evidence was consulted.
- What the human committed to.
- What happened afterward.

**4. Build on observability, don't rebuild it.**

CALIBRATE should integrate with existing agent infrastructure and produce interoperable exports where schemas permit.

The opportunity is not another agent-monitoring dashboard.

It is the portable, evidence-backed record of the human judgment exercised through those systems.
