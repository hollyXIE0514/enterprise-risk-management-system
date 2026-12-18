# Derivative Core Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Bring the existing Derivative-only calculation and static gate code into the new root as a testable, independent Python package without claiming enterprise valuation capability.

**Architecture:** Preserve the source package's `backend/app/derivative` layout so its imports and tests continue to work. Copy the pure calculation modules first, then the static catalog/term gates after the root document plan has supplied their JSON files. Run the existing data-free tests in the new root and keep the nested project untouched for provenance.

**Tech Stack:** Python 3.13 standard library, `unittest`, JSON catalogs; no market connection, MongoDB, Redis, or frontend runtime in this migration.

**Spec:** [Derivative standalone project design](../specs/2026-11-08-derivative-standalone-project-design.md). Depends on [project entry plan](2026-11-08-derivative-project-entry.md) Task 1 for root Git, Schema, and catalogs.

> **执行记录（2026-11-08）：** Task 1、2、3 分别完成于 `963e400`、`e377974`、`a3b2fbe`。来源仓库与新根目录的 Derivative 测试均为 98 项通过；所有导入文件哈希一致，目录路线仍为 `PLANNED`。这不代表企业适用的输入到输出链路已验收。

## Global Constraints

- Source at planning time: clean `00_共同资料/项目代码与文档` Git commit `c013fa588bf590b8d46df3d9dcd86baaf4a39c60`; verify again at execution.
- Copy specific files, leave originals and nested `.git` untouched, and record all copied files and source hashes in `docs/migration/source-map.md`.
- Do not create synthetic RiskCase bundles, enterprise positions, market observations, backtests, or stress results. Existing tests use only structural rejection cases or dimensionless mathematical constants.
- Keep all product/model/route states `PLANNED` until real terms, authorized market input, independent validation, and contract-specific checks are complete.
- No recursive or batch deletion; no `del /s`, `rd /s`, `rmdir /s`, `Remove-Item -Recurse`, or `rm -rf`.
- The new root is Derivative-only. Do not migrate the whole frontend, RiskCase implementation, report generator, task worker, MongoDB, or Redis merely to make imports pass.
- This plan copies unchanged, data-free tools and static gates only. Before implementing any new input consumer, Exposure logic, candidate selection, or valuation dispatch, complete the diagnosis-to-exposure design and cross-role contract/Schema review described in the spec.

## Review Focus

- A source module silently imports `app` outside `derivative`: inspect imports and fail the migrated test instead of copying unrelated services (Task 1).
- A test reads the old nested `docs/d0` through an absolute path: require root-local paths in gate tests (Task 2).
- Existing tests pass because the nested package is on `PYTHONPATH`: run from the new root with its own `backend` path and temporarily move the source location out of the test process path if needed (Tasks 1–2).
- A gate route changes from `PLANNED` to `SUPPORTED` during copying: compare catalog hashes and run the catalog-state test (Task 2).
- The root README says pricing tool tests prove actual enterprise valuations: update its current-state section to the observed capability level (Task 3).

---

### Task 1: Migrate pure calculation modules with their tests

**Files:**
- Create: `backend/app/__init__.py`, `backend/app/derivative/__init__.py`
- Create: `backend/app/derivative/pricing_analytic.py`, `pricing_linear.py`, `pricing_tree.py`, `pricing_combinations.py`, `pricing_strategies.py`, `pricing_path.py`, `pricing_priority_path.py`, `pricing_continuous_barrier.py`, `pricing_term_defined.py`, `pricing_multi.py`
- Create: `backend/tests/test_derivative_pricing_analytic.py`, `test_derivative_pricing_linear.py`, `test_derivative_pricing_tree.py`, `test_derivative_pricing_combinations.py`, `test_derivative_named_strategies.py`, `test_derivative_pricing_path.py`, `test_derivative_priority_path_tools.py`, `test_derivative_continuous_barrier.py`, `test_derivative_term_defined_payoffs.py`, `test_derivative_pricing_multi.py`
- Modify: `docs/migration/source-map.md`

**Interfaces:**
- Consumes: exact source-relative files under `00_共同资料/项目代码与文档/backend/`.
- Produces: importable `app.derivative.pricing_*` modules and ten existing unit test files, with no external service dependency.

- [x] **Step 1: Inspect source imports and baseline tests.** Run `rg -n '^(from|import) ' backend/app/derivative` and `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v` with working directory `00_共同资料/项目代码与文档`. Record Python version and test count. If imports reach non-Derivative application code, stop this task and document the dependency before copying.
- [x] **Step 2: Copy each listed module and test** to the same root-relative path, with no source edits. Compare SHA-256 per copied file and append paths/hashes to `docs/migration/source-map.md`.
- [x] **Step 3: Run the ten root test files** with `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v`; at this point only the ten Task 1 test files exist in the new root. Require zero failures and confirm the old nested repository is absent from `PYTHONPATH`.
- [x] **Step 4: Commit** after `git add backend/app/__init__.py backend/app/derivative backend/tests docs/migration/source-map.md`, `git diff --cached --check`, `git status --short`, and staged-file inspection with `git commit -m "refactor: migrate derivative pricing tools"`.

### Task 2: Migrate static gates, Schema consumers, and catalog checks

**Files:**
- Create: `backend/app/derivative/gates.py`, `backend/app/derivative/route_conditions.py`, `backend/app/derivative/term_checks.py`
- Create: `backend/tests/test_derivative_gates.py`, `backend/tests/test_derivative_route_conditions.py`, `backend/tests/test_derivative_term_checks.py`
- Modify: `docs/migration/source-map.md`

**Interfaces:**
- Consumes: root-local `docs/d0/agent-bundles.v2.schema.json`, `commodity-product-matrix.json`, `commodity-pricing-model-catalog.json`, `commodity-model-applicability.json`, and `derivative-contract-completeness.json` copied in the entry plan.
- Produces: static proposal, term, contract, report-handoff, and route-condition gates; all product/model routes still `PLANNED`.

- [x] **Step 1: Run the three source gate/term test files** in the nested repository and record the test count and result.
- [x] **Step 2: Copy the three modules and three tests** to matching root-relative paths. Compare SHA-256 and update `source-map.md`; do not change gate logic during migration.
- [x] **Step 3: Run the full thirteen-file Derivative suite** from the root with `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v`. Require no import errors and zero failures; inspect `gates.load_gate_catalogs()` path resolution and the two Schema test paths against root-local `docs/d0`.
- [x] **Step 4: Confirm gate status** by running the existing `test_static_catalogs_cover_every_product_without_enabling_pricing` and by comparing the copied catalog hashes. Do not mark any route supported on the strength of this migration.
- [x] **Step 5: Commit** after `git add backend/app/derivative backend/tests docs/migration/source-map.md`, `git diff --cached --check`, staged-file inspection, and a clean test run with `git commit -m "refactor: migrate derivative static gates"`.

### Task 3: Make the migrated package and status discoverable

**Files:**
- Create: `backend/pyproject.toml`
- Modify: `README.md`, `AGENT.md`, `docs/migration/source-map.md`

**Interfaces:**
- Consumes: Tasks 1–2 test evidence.
- Produces: a root-local Python project declaration (`name = "derivative-agent-core"`, `requires-python = ">=3.13"`) and accurate run instructions; no runtime dependency is added for these standard-library modules.

- [x] **Step 1: Add the minimal `backend/pyproject.toml`.** Do not copy the source project's FastAPI, MongoDB, Redis, or Uvicorn dependency list. Record only the package identity and Python floor for the migrated core.
- [x] **Step 2: Update `README.md` and `AGENT.md`** with the actual root test command, moved module paths, and observed test counts. Keep exposure normalization, candidate selection, `ModelRun`, contract generation, enterprise P&L, and `DerivativesBundle` as planned rather than implemented.
- [x] **Step 3: Run the root thirteen-file suite** with `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v`; run `git diff --check` and verify every root entry link still resolves.
- [x] **Step 4: Commit** with `git add backend/pyproject.toml README.md AGENT.md docs/migration/source-map.md` followed by `git diff --cached --check` and staged-path inspection, then `git commit -m "docs: document migrated derivative core"`.

**Exit:** A fresh checkout of the new root, without the old nested source tree, can import the Derivative core and run its existing thirteen data-free unit test files. It still requires contract review and owner-provided input before claiming enterprise-ready Derivative output. Later input, exposure, strategy, and integration work follows revised versions of the imported implementation plans after their contract gates close.
