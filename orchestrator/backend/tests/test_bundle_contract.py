"""M1 contract tests: schema examples plus cross-package semantic rules.

Freeze gate: wrong company, stale generation/hash, wrong commodity, wrong
direction and wrong market timing must each be rejected with a specific rule
id. These tests run the same checks the worker will run in D2.
"""

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from app.bundle_contract import check_chain

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs/d0/agent-bundles.v1.schema.json"
EXAMPLES_DIR = ROOT / "docs/d0/examples"

EXAMPLES = {
    "case": "qualitative-case-bundle.json",
    "derivatives": "derivatives-bundle.synthetic.json",
    "report": "report-result.synthetic.json",
    "case_nonsuccess": "case-bundle.nonsuccess.json",
    "derivatives_qualitative": "derivatives-bundle.qualitative.synthetic.json",
    "report_qualitative": "report-result.qualitative.synthetic.json",
}


def load(name):
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


class SchemaExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = load_text_schema()
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())

    def test_all_fixed_examples_are_structurally_valid(self):
        for key, filename in EXAMPLES.items():
            with self.subTest(example=key):
                errors = list(self.validator.iter_errors(load(filename)))
                self.assertEqual(errors, [], msg=f"{filename}: {[e.message for e in errors]}")


def load_text_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


class CrossPackageChainTests(unittest.TestCase):
    """The frozen chain: one task, one company, one generation, one input hash."""

    @classmethod
    def setUpClass(cls):
        cls.case = load(EXAMPLES["case"])
        cls.derivatives = load(EXAMPLES["derivatives"])
        cls.report = load(EXAMPLES["report"])

    def test_frozen_chain_passes(self):
        self.assertEqual(
            check_chain(self.case, self.derivatives, self.report),
            [],
        )

    def test_case_alone_passes_internal_checks(self):
        self.assertEqual(check_chain(self.case), [])

    def assert_rejected(self, expected_rule, mutate):
        case = copy.deepcopy(self.case)
        derivatives = copy.deepcopy(self.derivatives)
        report = copy.deepcopy(self.report)
        mutate(case, derivatives, report)
        rules = [v.rule for v in check_chain(case, derivatives, report)]
        self.assertIn(expected_rule, rules, msg=f"expected {expected_rule}, got {rules}")

    # 错主体：链上任何一个包换了 company_id 都必须被拒
    def test_wrong_company_on_derivatives_is_rejected(self):
        self.assert_rejected("envelope:company_id", lambda c, d, r: d.update(company_id="OTHER-COMPANY"))

    # 错企业：case 包内部步骤引用了别的主体
    def test_case_step_pointing_at_other_company_is_rejected(self):
        def mutate(case, derivatives, report):
            case["risk_paths"][0]["business_link"]["company_id"] = "OTHER-COMPANY"
        self.assert_rejected("company:step", mutate)

    # 旧代次：上游换了 generation，下游旧包必须被拒
    def test_stale_generation_is_rejected(self):
        self.assert_rejected("envelope:generation_id", lambda c, d, r: c.update(generation_id="SYNTHETIC-GEN-2"))

    # 输入哈希不一致：同代次不同输入必须被拒
    def test_input_hash_mismatch_is_rejected(self):
        new_hash = "1" * 64
        self.assert_rejected(
            "envelope:input_hash",
            lambda c, d, r: c.update(input_hash=new_hash),
        )

    def test_model_run_with_other_input_hash_is_rejected(self):
        self.assert_rejected(
            "model:input_hash",
            lambda c, d, r: d["model_runs"][0].update(input_hash="2" * 64),
        )

    # 错商品：敞口的商品不在 case 包风险路径覆盖范围内
    def test_unknown_commodity_is_rejected(self):
        def mutate(case, derivatives, report):
            derivatives["exposures"][0]["commodity_role"]["value"] = "未申报商品X"
        self.assert_rejected("commodity:unknown", mutate)

    # 错方向：商品匹配但方向与风险路径相反
    def test_direction_mismatch_is_rejected(self):
        def mutate(case, derivatives, report):
            derivatives["exposures"][0]["direction"]["value"] = "OUTPUT_REVENUE"
        self.assert_rejected("direction:mismatch", mutate)

    # 错行情时点：行情快照晚于报告基准日
    def test_future_market_snapshot_is_rejected(self):
        def mutate(case, derivatives, report):
            derivatives["model_runs"][0]["market_as_of"] = "2026-10-30"
        self.assert_rejected("model:market_as_of", mutate)

    # 引用断链：下游指向不存在的上游包 ID
    def test_broken_case_bundle_link_is_rejected(self):
        self.assert_rejected(
            "link:case_bundle_id",
            lambda c, d, r: d.update(case_bundle_id="CASE-BUNDLE-SOMEONE-ELSE"),
        )

    def test_broken_derivatives_bundle_link_is_rejected(self):
        self.assert_rejected(
            "link:derivatives_bundle_id",
            lambda c, d, r: r.update(derivatives_bundle_id="DERIV-BUNDLE-SOMEONE-ELSE"),
        )

    # 非成功包不得被下游消费
    def test_non_success_case_bundle_cannot_feed_derivatives(self):
        case = load(EXAMPLES["case_nonsuccess"])
        violations = check_chain(case, copy.deepcopy(self.derivatives))
        rules = [v.rule for v in violations]
        self.assertIn("link:case_outcome", rules)

    # QUANTIFIED 分支必须挂已核验的模型运行
    def test_quantified_with_unchecked_model_run_is_rejected(self):
        def mutate(case, derivatives, report):
            derivatives["model_runs"][0]["validation_status"] = "PENDING"
        self.assert_rejected("branch:quantified-validation", mutate)

    def test_quantified_with_missing_model_run_is_rejected(self):
        self.assert_rejected(
            "ref:model_run",
            lambda c, d, r: d["proposals"][0].update(model_run_id="SYNTHETIC-MODELRUN-GHOST"),
        )

    def test_proposal_pointing_at_unknown_exposure_is_rejected(self):
        self.assert_rejected(
            "ref:exposure",
            lambda c, d, r: d["proposals"][0].update(exposure_id="SYNTHETIC-EXPOSURE-GHOST"),
        )

    # 报告层：章节必须恰好 1..12；主张映射必须落在已有章节和模型运行上
    def test_report_missing_chapter_is_rejected(self):
        def mutate(case, derivatives, report):
            report["chapters"] = report["chapters"][:11]
        self.assert_rejected("report:chapters", mutate)

    def test_claim_anchored_to_unknown_model_run_is_rejected(self):
        def mutate(case, derivatives, report):
            report["claim_mappings"][2]["model_run_id"] = "SYNTHETIC-MODELRUN-GHOST"
        self.assert_rejected("report:claim-model-run", mutate)

    def test_quantitative_report_without_quantified_branch_is_rejected(self):
        def mutate(case, derivatives, report):
            report["branch_statuses"][0]["branch_status"] = "QUALITATIVE_ONLY"
        self.assert_rejected("report:quantitative-no-quantified", mutate)

    def test_report_ready_with_blocking_validation_is_rejected(self):
        def mutate(case, derivatives, report):
            report["validation_results"] = ["BLOCKING"]
        self.assert_rejected("report:blocked-ready", mutate)

    def test_branch_status_with_wrong_exposure_is_rejected(self):
        def mutate(case, derivatives, report):
            report["branch_statuses"][0]["exposure_id"] = "SYNTHETIC-EXPOSURE-OTHER"
        self.assert_rejected("ref:branch_exposure", mutate)

    # --- A 复验（2026-11-16）指出的 P0 缺陷，以下反例固化其全部变异 ---

    def test_claim_anchored_to_ghost_evidence_is_rejected(self):
        """A 复验 P0-3.1：EVIDENCE 锚点必须真实存在。"""
        def mutate(case, derivatives, report):
            report["claim_mappings"][0]["anchor_id"] = "GHOST-EVIDENCE"
        self.assert_rejected("report:claim-anchor", mutate)

    def test_claim_anchored_to_ghost_risk_path_is_rejected(self):
        def mutate(case, derivatives, report):
            report["claim_mappings"][1]["anchor_id"] = "GHOST-RISK-PATH"
        self.assert_rejected("report:claim-anchor", mutate)

    def test_claim_anchored_to_ghost_case_record_is_rejected(self):
        def mutate(case, derivatives, report):
            report["claim_mappings"].append({
                "claim_id": "SYNTHETIC-CLAIM-4", "chapter_number": 5,
                "anchor_type": "CASE_RECORD", "anchor_id": "GHOST-CASE",
                "model_run_id": None, "field_path": None,
            })
        self.assert_rejected("report:claim-anchor", mutate)

    def test_model_run_anchor_id_mismatch_is_rejected(self):
        """A 复验 P0-3.1：MODEL_RUN 锚的 anchor_id 必须等于 model_run_id。"""
        def mutate(case, derivatives, report):
            report["claim_mappings"][2]["anchor_id"] = "OTHER-RUN"
        self.assert_rejected("report:claim-anchor", mutate)

    def test_claim_field_path_unreachable_is_rejected(self):
        """A 复验 P0-3.1：field_path 必须在 ModelRun.results 中可解析。"""
        def mutate(case, derivatives, report):
            report["claim_mappings"][2]["field_path"] = "results.nonexistent.deep"
        self.assert_rejected("report:claim-field-path", mutate)

    def test_report_can_omit_no_branch_status(self):
        """A 复验 P0-3.2：每个 proposal 必须恰好一条分支状态。"""
        def mutate(case, derivatives, report):
            report["branch_statuses"] = report["branch_statuses"][:1]  # 丢掉期权停估状态
        self.assert_rejected("report:branch-coverage", mutate)

    def test_duplicate_bundle_id_across_chain_is_rejected(self):
        """A 复验 P0-3.3：链上三个 bundle_id 必须两两不等。"""
        def mutate(case, derivatives, report):
            report["bundle_id"] = case["bundle_id"]
        self.assert_rejected("envelope:bundle_id-unique", mutate)

    # --- A 复验 P1-4：claim_id 查重 ---

    def test_duplicate_claim_id_is_rejected(self):
        def mutate(case, derivatives, report):
            report["claim_mappings"].append(dict(report["claim_mappings"][0]))
        self.assert_rejected("report:claim-id-unique", mutate)


class SchemaNegativeTests(unittest.TestCase):
    """Structural rejections added in the M1 revision."""

    @classmethod
    def setUpClass(cls):
        cls.validator = Draft202012Validator(load_text_schema(), format_checker=FormatChecker())

    def assert_invalid(self, bundle):
        self.assertTrue(list(self.validator.iter_errors(bundle)), "expected schema rejection")

    def test_bundle_without_stable_id_is_rejected(self):
        bundle = load(EXAMPLES["case"])
        bundle.pop("bundle_id")
        self.assert_invalid(bundle)

    def test_quantified_proposal_without_terms_version_is_rejected(self):
        bundle = load(EXAMPLES["derivatives"])
        bundle["proposals"][0]["terms_version"] = None
        self.assert_invalid(bundle)

    def test_model_run_anchor_without_field_path_is_rejected(self):
        bundle = load(EXAMPLES["report"])
        bundle["claim_mappings"][2]["field_path"] = None
        self.assert_invalid(bundle)

    def test_evidence_anchor_carrying_model_fields_is_rejected(self):
        bundle = load(EXAMPLES["report"])
        bundle["claim_mappings"][0]["field_path"] = "results.x"
        self.assert_invalid(bundle)

    def test_success_bundle_without_risk_paths_is_rejected(self):
        bundle = load(EXAMPLES["case"])
        bundle["risk_paths"] = []
        self.assert_invalid(bundle)

    def test_success_bundle_claiming_no_gaps_is_rejected(self):
        bundle = load(EXAMPLES["case"])
        bundle["data_gaps"] = []
        self.assert_invalid(bundle)

    def test_non_success_bundle_without_gap_code_is_rejected(self):
        bundle = load(EXAMPLES["case_nonsuccess"])
        bundle.pop("gap_code")
        self.assert_invalid(bundle)

    def test_gap_chapter_without_gap_detail_is_rejected(self):
        bundle = load(EXAMPLES["report"])
        for chapter in bundle["chapters"]:
            if chapter["status"] == "GAP":
                chapter.pop("gap")
                self.assert_invalid(bundle)
                return
        self.fail("fixture has no GAP chapter to mutate")

    def test_gap_chapter_cannot_carry_content(self):
        bundle = load(EXAMPLES["report"])
        for chapter in bundle["chapters"]:
            if chapter["status"] == "GAP":
                chapter["content"] = "缺数章节不得同时携带正文"
                self.assert_invalid(bundle)
                return
        self.fail("fixture has no GAP chapter to mutate")


class FreezeRevisionRulesTests(unittest.TestCase):
    """2026-12-06 冻结版修订新增规则：deterministic_fields / demo_label_propagation。"""

    def test_deterministic_judgment_fields_require_deterministic_method(self):
        case = load(EXAMPLES["case"])
        company_id = case["company_id"]
        provenance = {"source_type": "DERIVED", "verification_method": "LLM 综合判断",
                      "verification_status": "CHECKED", "reference_id": "REF-1", "version": "1"}
        field = {"value": 0.72, "unit": None, "provenance": provenance, "field_status": "DERIVED"}
        case["case_records"] = [{
            "case_record_id": "CR-JUDGE-1", "company_id": company_id, "commodity": "碳酸锂",
            "occurred_period": "2025", "reference_ids": ["REF-1"], "summary": "演示判定字段",
            "transfer_boundary": "仅背景",
            "indicators": {"score": field},
        }]
        rules = {v.rule for v in check_chain(case)}
        self.assertIn("deterministic_fields", rules)
        # 修复为确定性代码产出后通过。
        case["case_records"][0]["indicators"]["score"]["provenance"]["verification_method"] = \
            "DETERMINISTIC: 五维十五指标加权（确定性代码，可复算）"
        self.assertNotIn("deterministic_fields", {v.rule for v in check_chain(case)})

    def test_demo_assumption_labels_propagate_to_report_claims(self):
        case = load(EXAMPLES["case"])
        report = load(EXAMPLES["report"])
        company_id = case["company_id"]
        demo_record = {
            "case_record_id": "CR-DEMO-1", "company_id": company_id, "commodity": "碳酸锂",
            "occurred_period": "2025", "reference_ids": ["REF-DEMO"], "summary": "演示档案案例",
            "transfer_boundary": "演示数据，不得用于真实结论",
            "provenance": {"source_type": "DEMO_ASSUMPTION"},
        }
        case["case_records"] = [demo_record]
        chapter_number = report["claim_mappings"][0]["chapter_number"]
        report["claim_mappings"].append({
            "claim_id": "CLAIM-DEMO-ANCHOR", "chapter_number": chapter_number,
            "anchor_type": "CASE_RECORD", "anchor_id": "CR-DEMO-1",
        })
        rules = {v.rule for v in check_chain(case, None, report)}
        self.assertIn("demo_label_propagation", rules)
        report["demo_markers"] = ["CR-DEMO-1"]
        self.assertNotIn("demo_label_propagation", {v.rule for v in check_chain(case, None, report)})


if __name__ == "__main__":
    unittest.main()
