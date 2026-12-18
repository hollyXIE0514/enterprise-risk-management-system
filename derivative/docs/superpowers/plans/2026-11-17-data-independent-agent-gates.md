# Data Independent Derivative Gates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the deterministic, data independent boundaries that can be built before RiskCase delivers an accepted v2 bundle.

**Architecture:** Validate envelope and field provenance before any calculation. Keep supplement requests tied to a frozen input generation. Accept LLM proposals only as bounded IDs and rationales, never numeric output. Compare only externally checked scenario results under one frozen evaluation protocol. Prepare contract drafts only from exact sourced terms and contexts; never fill missing clauses.

**Tech Stack:** Python 3.13 standard library, existing catalog JSON, `unittest`.

**Spec:** [Input field contract](../../d0/derivative-input-field-dictionary.md), [calculation checks](../../d0/derivative-calculation-checks.md), [contract handoff](../../d0/derivative-contract-handoff.md), and [v2 Schema draft](../../d0/agent-bundles.v2.schema.json).

## Constraints

- No fabricated RiskCase bundle, enterprise values, market quotes, scenarios, or formal valuation claims.
- No product/model route activation without authorized real-input verification and independent numerical checks.
- Preserve source, permission, generation, input hash, term and report references; reject unknown rights.
- Existing user files, including RiskCase raw materials, must remain untouched; no batch or recursive deletion.

## Tasks

### 1. Input acceptance guard

- [x] Test and implement envelope, timestamps, source/permission references, field status, internal-use rights, same-generation and market publication cutoff checks in `input_acceptance.py`.
- [x] Run focused and full tests.

### 2. Versioned data needs and supplement requests

- [x] Test and implement gap records and deterministic supplement requests with exact upstream IDs, field path, required permission and frozen base identity in `data_requirements.py`.
- [x] Run focused and full tests.

### 3. Bounded LLM proposal intake

- [x] Test and implement a strict parser for product, term, model, method and route IDs; reject model-supplied numeric outputs or unauthorized source claims in `proposals.py`.
- [x] Run focused and full tests.

### 4. Frozen evaluation protocol and ranking gate

- [x] Test and implement a versioned protocol and deterministic ranking over checked scenario results, with explicit constraint exclusions and complexity components in `selection.py`.
- [x] Run focused and full tests.

### 5. Contract preparation boundary

- [x] Test and implement a draft assembler that copies only explicitly bound RiskCase terms and contracting context, records missing fields, versions and hashes, and refuses to claim a complete contract without all required clauses. Existing gates check verification; no semantic checker means incomplete.
- [x] Run focused and full tests.

### 6. Documentation and final audit

- [x] Update capability/status docs; check remaining code-only product/model gaps separately from true RiskCase blockers.
- [x] Run full tests, compilation and `git diff --check`; report what remains blocked by data or external integration. On 2026-11-17 the root suite ran 240 tests with zero failures; compilation and tracked-file diff checks passed.

## Remaining boundaries

The above tasks establish independent guards; they do not constitute a runnable Derivative Agent. A fail-closed validator now implements the keywords used by the current v2 Schema, but has not been exercised against a complete real payload. Exact cross-bundle references and field-to-parameter mapping, product-specific contract semantics, model calibration/independent verification, `ModelRun` and `DerivativesBundle` construction, and external adapter orchestration are still open. Real-input acceptance, route enablement and end-to-end enterprise valuation require the agreed RiskCase v2 payload and integration contracts. The mathematical catalogue also has explicitly documented structure/model limitations; no `PLANNED` status is changed by this plan.
