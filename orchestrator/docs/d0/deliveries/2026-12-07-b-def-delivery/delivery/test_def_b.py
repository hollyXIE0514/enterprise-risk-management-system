import json
from pathlib import Path
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
CASE = HERE.parent / "A-bundle-reference.json"


class PairingTests(unittest.TestCase):
    def test_frozen_pair_quantity_and_checked_model(self):
        import derive_v1

        case = json.loads(CASE.read_bytes())
        result = derive_v1.build_bundle(case, "all-products")
        exposure, = result["exposures"]
        for key in ("schema_version", "task_id", "company_id", "generation_id", "input_version", "input_hash", "as_of"):
            self.assertEqual(result[key], case[key])
        self.assertEqual(result["case_bundle_id"], case["bundle_id"])
        self.assertEqual(exposure["risk_path_id"], case["risk_paths"][0]["risk_path_id"])
        self.assertEqual(exposure["quantity"]["value"], 90)
        self.assertEqual((exposure["locked_quantity"]["value"], exposure["open_quantity"]["value"]), (20, 70))
        self.assertEqual(exposure["unreconciled_quantity"]["value"], 0)
        self.assertEqual(exposure["quantity"]["provenance"]["source_type"], "DEMO_ASSUMPTION")
        self.assertEqual(len(result["proposals"]), 57)
        self.assertTrue(all(p["contract_terms"]["notional"] == 40 for p in result["proposals"]))
        model, = result["model_runs"]
        self.assertEqual(model["validation_status"], "CHECKED")
        self.assertEqual(model["market_as_of"], "2025-12-31")
        self.assertEqual(model["results"]["variation_present_value"]["value"], 400_000)
        self.assertEqual(result, derive_v1.build_bundle(case, "all-products"))

    def test_suspended_bundle_has_terms_and_no_valuation(self):
        import derive_v1

        result = derive_v1.build_bundle(json.loads(CASE.read_bytes()), "valuation-suspended")
        self.assertEqual(result["model_runs"], [])
        proposal, = result["proposals"]
        self.assertEqual(proposal["branch_status"], "VALUATION_SUSPENDED")
        self.assertIsNone(proposal["model_run_id"])
        self.assertEqual(proposal["contract_terms"]["notional"], 40)

    def test_altered_case_cannot_reuse_approved_evidence(self):
        import derive_v1

        case = json.loads(CASE.read_bytes())
        case["risk_paths"][0]["direction_code"] = "OUTPUT_REVENUE"
        with self.assertRaisesRegex(ValueError, "CASE_REFERENCE_MISMATCH"):
            derive_v1.build_bundle(case, "all-products")

    def test_unconfigured_copy_has_no_implicit_positive_profile(self):
        import derive_v1

        with self.assertRaisesRegex(ValueError, "CASE_PROFILE_REQUIRED"):
            derive_v1.profile_for_case(HERE / "external-copy" / "CaseAnalysisBundle.json")

    def test_quantity_and_terms_fail_even_with_a_recomputed_content_hash(self):
        import derive_v1

        case = json.loads(CASE.read_bytes())
        for section, key, value, error in (
                ("exposures", "locked_quantity", {"value": 19}, "QUANTITY_RECONCILIATION_FAILED"),
                ("proposals", "contract_terms", {"notional": 0}, "CONTRACT_TERMS_INVALID")):
            with self.subTest(section=section):
                result = derive_v1.build_bundle(case, "valuation-suspended")
                result[section][0][key].update(value)
                result.pop("content_hash")
                result["content_hash"] = derive_v1.digest(result)
                with self.assertRaisesRegex(ValueError, error):
                    derive_v1.validate_delivery(case, result)

    def test_http_both_fixture_profiles_and_mismatched_generation(self):
        from derivative_service import make_server

        with make_server("127.0.0.1", 0, CASE.parent, HERE / "generated") as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join, 5)
            url = f"http://127.0.0.1:{server.server_port}/derive"
            case = json.loads(CASE.read_bytes())

            def post(case_path, generation=None):
                request = Request(url, json.dumps(
                    {"case_bundle_path": str(case_path), "task_id": case["task_id"],
                     "generation_id": generation or case["generation_id"]}
                ).encode("utf-8"), {"Content-Type": "application/json"}, method="POST")
                return urlopen(request, timeout=5)

            try:
                for case_path, profile, model_runs in (
                        (CASE, "all-products", 1),
                        (HERE / "suspended-case" / "CaseAnalysisBundle.json", "valuation-suspended", 0)):
                    with self.subTest(profile=profile), post(case_path) as response:
                        self.assertEqual(response.status, 200)
                        path = Path(json.load(response)["derivatives_bundle_path"])
                        self.assertTrue(path.is_absolute())
                        product = json.loads(path.read_bytes())
                        self.assertEqual(product["fixture_profile"], profile)
                        self.assertEqual(len(product["model_runs"]), model_runs)
                with self.assertRaises(HTTPError) as mismatch:
                    post(CASE, "ANOTHER_GENERATION")
                self.assertEqual(mismatch.exception.code, 409)
                with self.assertRaises(HTTPError) as outside:
                    post(HERE.parents[3] / "AGENT.md")
                self.assertEqual(outside.exception.code, 400)
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
