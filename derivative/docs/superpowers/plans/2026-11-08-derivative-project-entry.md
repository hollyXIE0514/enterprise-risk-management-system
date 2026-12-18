# Derivative Project Entry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Make the current directory the maintainable Derivative project root, with authoritative project guidance and a portable copy of the design and contract sources needed to continue work.

**Architecture:** Start a new root Git repository while retaining the nested handoff repository untouched as a provenance source. Copy selected documents to their final relative paths, record the source commit, then write concise root guidance that distinguishes verified code, plans, and pending input. The root `AGENTS.md` loads the full `AGENT.md`; `README.md` is the human entry.

**Tech Stack:** Markdown, JSON, Git, PowerShell, Python 3.13 for optional link checking.

**Spec:** [Derivative standalone project design](../specs/2026-11-08-derivative-standalone-project-design.md).

> **执行记录（2026-11-08）：** Task 1 完成于 `25cbed0`，Task 2 完成于 `579a942`。导入文件逐项通过 SHA-256 核对，根目录入口链接检查通过。原文两处用于 Markdown 换行的尾随空格保留，原因见本机执行记录；旧交接文件未删除。

> **后续进展：** 本计划导入的是历史草案快照；新根目录的敞口生产责任修订见 [2026-11-08 对齐计划](2026-11-08-exposure-ownership-alignment.md)。历史任务文字不代替当前契约。

## Global Constraints

- The root is Derivative only; RiskCase and DerivReport are upstream/downstream interfaces.
- Do not delete files or directories in batches or recursively. Do not use `del /s`, `rd /s`, `rmdir /s`, `Remove-Item -Recurse`, or `rm -rf`.
- Do not create enterprise, market, or simulated test inputs. The owner will supply the authorized input later.
- Imported documents are source snapshots until the responsibility and Schema revisions receive cross-role review. Do not silently promote draft contracts to frozen contracts.
- Keep the nested Git repository and handoff files in place during this plan. Do not copy `.git`, `runtime`, secrets, local environment, or generated HTML into the new root Git repository.
- The source repository observed at planning time is clean on `team-handoff-2026-11-05`, commit `c013fa588bf590b8d46df3d9dcd86baaf4a39c60`; verify it again at execution time.

## Review Focus

- A new agent reads only root `AGENTS.md`: it must immediately reach `AGENT.md` and the no-batch-delete rule (Task 2 verification).
- A handoff Markdown link points into a non-portable nested path: copied authority docs and root entry links must resolve inside the new root or explicitly say they are migration-only (Tasks 1–2 verification).
- The README claims an implemented Derivative bundle or market valuation because pure kernels exist: keep capability levels distinct (Task 2 verification).
- Old v2 `exposures[]` ownership conflicts with the new diagnosis-to-exposure decision: mark the conflict and contract review gate, do not resolve it by prose alone (Task 2 verification).
- A root Git add accidentally includes the nested project or handoff artifacts: confirm ignored paths and staged files before every commit (Tasks 1–2 verification).

---

### Task 1: Create root version control and import the authoritative reading set

**Files:**
- Create: `.gitignore`
- Create: `docs/migration/source-map.md`
- Create: `GLOSSARY.md`
- Create: `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`
- Create: `docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md`
- Create: `docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md`
- Create: `docs/d0/contracts.md`, `docs/d0/agent-bundles.v1.schema.json`, `docs/d0/agent-bundles.v2.schema.json`
- Create: `docs/d0/derivative-input-field-dictionary.md`, `docs/d0/derivative-calculation-checks.md`, `docs/d0/derivative-contract-handoff.md`, `docs/d0/derivative-contract-completeness.json`
- Create: `docs/d0/commodity-product-matrix.json`, `docs/d0/commodity-pricing-model-catalog.json`, `docs/d0/commodity-model-applicability.json`, `docs/d0/commodity-term-event-spec.md`, `docs/d0/commodity-pricing-tools.md`, `docs/d0/commodity-product-readiness-matrix.md`
- Create: `docs/team/2026-11-07-RiskCase交付Derivative输入清单.md`, `docs/team/2026-11-07-RiskCase交付Derivative字段与口径.md`
- Create: `docs/superpowers/plans/2026-11-07-derivative-input-contract.md`, `docs/superpowers/plans/2026-11-07-commodity-pricing-engines.md`, `docs/superpowers/plans/2026-11-07-derivative-selection-integration.md`

**Interfaces:**
- Consumes: exact source files of the same relative names under `00_共同资料/项目代码与文档/`, except the risk-diagnosis handoff source is the current root `00_风险诊断到敞口分析_职责与任务调整_2026-11-08.md`.
- Produces: root-local design, contract, schema, catalog, and plan paths that the new entry files can link to. `docs/migration/source-map.md` records source paths, source commit, copy date, and imported-draft status.

- [x] **Step 1: Verify the source and root state.** Run `git -C '00_共同资料/项目代码与文档' status --short --branch` and `git -C '00_共同资料/项目代码与文档' rev-parse HEAD`; require a clean source and record any differing commit in `source-map.md`. Confirm the current root has no `.git` and inspect root files before `git init -b main`.
- [x] **Step 2: Create `.gitignore`.** Ignore the existing `00_共同资料/`, `04_Derivative_项目负责人/`, root `00_从这里开始.*`, root `00_风险诊断到敞口分析_职责与任务调整_2026-11-08.md`, `阅读样式.css`, `runtime/`, Python caches, virtual environments, secrets, logs, and generated outputs. Keep `docs/`, `backend/`, `README.md`, `AGENT.md`, and `AGENTS.md` trackable.
- [x] **Step 3: Copy the listed documents one explicit file at a time** into matching root-relative paths; copy the risk-diagnosis handoff to its new stable path. Preserve source content initially and create `source-map.md`; do not move or delete the originals.
- [x] **Step 4: Verify every copied file** by comparing SHA-256 with its source before making any content corrections. Check every root entry link added later with `Test-Path`; distinguish intentionally deferred links inside imported historical documents in `source-map.md`.
- [x] **Step 5: Commit the imported reading set.** Run `git add .gitignore GLOSSARY.md docs`, `git status --short`, `git diff --cached --check`, and inspect `git diff --cached --name-only`; require no nested handoff path or sensitive artifact. Commit with `git commit -m "docs: establish derivative project sources"`.

### Task 2: Write the root entry and agent instructions

**Files:**
- Create: `README.md`
- Create: `AGENT.md`
- Create: `AGENTS.md`
- Modify: `docs/migration/source-map.md`

**Interfaces:**
- Consumes: root-local design, imported specifications, contracts, plans, and source map from Task 1.
- Produces: `README.md` as the project orientation, `AGENT.md` as the complete Derivative working brief, `AGENTS.md` as the short auto-loaded pointer and immediate safety rules.

- [x] **Step 1: Draft `README.md`.** Include overall system purpose, Derivative responsibility and non-responsibility, incoming/outgoing artifacts, verified current state, staged build route, owner-supplied input gate, navigation links, and the distinction between independent Derivative checks and later system-level report validation. The current state must say pure math and static gates exist in the source snapshot, while exposure analysis, runtime selection, `ModelRun` pipeline and formal bundle are still open.
- [x] **Step 2: Draft `AGENT.md`.** State the exact read order (`README.md` → this design → approved Derivative design → diagnosis handoff → contracts/Schema → current plans/status), responsibility and input/output rules, unknown/conflict/permission/lineage/stop-estimation gates, code-only calculation, model verification, owner-supplied data rule, scope of standalone tests, and how to update authoritative documents before changing contracts. Do not paste the product matrix or field dictionary into the prompt.
- [x] **Step 3: Draft `AGENTS.md`.** In a short file, direct coding agents to read `AGENT.md`, give priority to current user instructions, and repeat the no-batch-delete rule. During migration, state that the nested source repository's `AGENTS.md` applies only inside that nested source tree, not to the new root's files.
- [x] **Step 4: Verify the entry.** Check every local Markdown link in the three root files resolves; search for false completion claims (`已实现`, `已支持`, `正式报告`, `市场报价`) and inspect context. Confirm `README.md` and `AGENT.md` distinguish design targets from observed code. Confirm the responsibility boundary agrees with the 2026-11-08 handoff and the imported v2 draft is marked for review.
- [x] **Step 5: Commit the entry.** Run `git add README.md AGENT.md AGENTS.md docs/migration/source-map.md`, `git diff --cached --check`, inspect staged paths and diff, then `git commit -m "docs: add derivative project entry and agent guidance"`.

**Exit:** A new developer can open only the current root and find the system context, Derivative scope, current state, authoritative documents, construction order, data gate, and safety rules. Source snapshots and old handoff folders remain present but are not the new project's entry.
