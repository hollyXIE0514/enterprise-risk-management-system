# Typed RiskCase Value Shapes Plan

**Goal:** Make the high-risk `OBJECT` payloads in RiskCase v2 inspectable by deterministic code without fabricating a company or market package.

**Constraints:** Preserve the two existing RiskCase handoff files. Do not change any route from `PLANNED`. No invented enterprise, market or contract fixture. Unknown or unparseable payloads remain gaps.

1. Document required internal keys and their source/permission links in the existing RiskCase field dictionary. Keep it a draft pending cross-owner review.
2. Add a bounded structural parser for underlying, exercise, observation, quote-convention, schedule and expression nodes. Reject arbitrary executable formula text and unknown operations.
3. Test only structural negatives and mathematical identities; run the full Derivative suite and update capability limits.

**Dependency:** Product-specific semantic validation and exact object-to-pricing-parameter mapping need the actual RiskCase value structures and approved clause records. The generic parser must not imply that a named product is supported.
