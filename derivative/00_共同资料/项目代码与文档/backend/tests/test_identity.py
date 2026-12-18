import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.identity import candidate_for_confirmation, candidates_for_name


class IdentityCandidateTests(unittest.TestCase):
    def test_pilot_alias_has_traceable_listed_entity_candidate(self):
        candidates = candidates_for_name(" 湖南裕能 ")
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].company_id, "301358.SZ")
        self.assertEqual(candidates[0].legal_name, "湖南裕能新能源电池材料股份有限公司")
        self.assertEqual(candidates[0].source_id, "HYNE-2026-Q3")
        self.assertEqual(candidates[0].source_url,
                         "https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF")

    def test_unknown_and_partial_names_do_not_match(self):
        self.assertEqual(candidates_for_name("裕能"), ())
        self.assertEqual(candidates_for_name("湖南裕能循环"), ())

    def test_confirmation_must_match_candidate_and_input_name(self):
        self.assertIsNone(candidate_for_confirmation("湖南裕能", "OTHER"))
        self.assertIsNone(candidate_for_confirmation("牧原股份", "301358.SZ"))
        self.assertEqual(candidate_for_confirmation("湖南裕能", "301358.SZ").company_id, "301358.SZ")


if __name__ == "__main__":
    unittest.main()
