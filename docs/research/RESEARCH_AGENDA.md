# MetricGate: Governed Semantic Layer & Verified SQL Compiler for AI Agents — Research Agenda & IP Provenance

**Repository:** `metricgate`  
**Focus:** - **Full Spec:** [MetricGate: Governed Semantic Layer & Verified SQL Compiler for AI Agents](https://docs.google.com/document/d/14GDOzHdHf280sDef7me7GMHKCIDbCiWZQqnz69G8GLE/edit?usp=drivesdk&ouid=110227624285917376281)

## 1. Core Research Questions
1. **Deterministic Verification:** How do we guarantee verifiable, low-latency correctness and auditability where generic foundation models hallucinate or fail silently?
2. **Domain Adaptation & Efficiency:** What specialized algorithms, schemas, or compact models minimize cost per successful outcome while beating general-purpose baselines?
3. **Resilience & Privacy:** How do we deliver high reliability under intermittent connectivity, strict data-residency laws, and adversarial threat models?

## 2. Experimental Discipline
- Review prior art and established open standards before claiming novelty (never reinvent standard cryptography or protocols unnecessarily).
- Record every hypothesis, baseline, dataset version, and negative finding in `experiments/`.
- Clearly separate synthetic, laboratory, pilot, and production measurements.

## 3. IP & Data Rights Provenance
- Document all open-source dependencies and license obligations.
- Separate Apache-2.0 / OSS core logic from proprietary models, curated datasets, or commercial enterprise extensions.
- Never train on or reuse customer data without explicit lawful authorization.
