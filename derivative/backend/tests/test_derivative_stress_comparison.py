from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.app.derivative import simulation_riskcase as rc
from backend.app.derivative import simulation_multibatch as mb
from backend.app.derivative import stress_comparison as sc
from backend.app.derivative.decision_view import decision_view

ROOT = Path(__file__).resolve().parents[2]


class ComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = json.loads((ROOT / '仿真数据/湖南裕能业务原型_v2.json').read_bytes())
        cls.template['market']['path_count'] = 100
        cls.template['business']['profiles'] = cls.template['business']['profiles'][:1]

    def test_model_switch_and_primary_seed_do_not_change_comparison(self):
        case = deepcopy(self.template)
        enabled = mb.run_multibatch(case)
        case['market']['windows'][0]['path_seed'] += 10
        changed = mb.run_multibatch(case)
        case['market'] = {'stress': case['market']['stress'], 'garch_enabled': False}
        with patch.object(mb, 'simulate_garch', side_effect=AssertionError):
            disabled = mb.run_multibatch(case)
        self.assertNotEqual(enabled['path_hashes']['DECISION'], changed['path_hashes']['DECISION'])
        for result in (changed, disabled):
            self.assertEqual(result['protocol_hash'], enabled['protocol_hash'])
            for key in ('ranking', 'perspectives', 'leave_one_out', 'reference_id', 'quantity_sensitivity'):
                self.assertEqual(result['profiles']['BASE'][key], enabled['profiles']['BASE'][key])
        self.assertFalse(disabled['path_hashes'])
        for row in disabled['profiles']['BASE']['candidates'].values():
            self.assertIsNone(row['p95_liquidity_cny'])
            self.assertIsNone(row['tail_shortfall_cny'])

    def test_offline_skips_fit_and_replay_still_reconciles(self):
        with patch.object(rc, '_fit_garch', side_effect=AssertionError):
            case = rc.build_riskcase_case(self.template, ROOT / 'RiskCase_data', garch=False)
        case['policy'].update(objective='premium', allow_short_options=False,
                              allow_path_options=False, max_coverage=0.4)
        result = mb.run_multibatch(case)
        p = result['profiles']['BASE']
        self.assertNotIn("short_options", [x["key"] for x in decision_view(
            p, result["evaluation_protocol"])["previews"]])
        self.assertEqual(result['market_model']['status'], 'DISABLED')
        self.assertEqual(p['reference_id'], p['perspectives']['premium'])
        self.assertEqual(p['conditional_id'], p['reference_id'])
        self.assertIsNone(p['adopted_id'])
        self.assertEqual(p['selected_contract']['candidate_id'], p['reference_id'])
        self.assertTrue(p['quantity_sensitivity'][p['reference_id']])
        for k in p['ranking']:
            for leg in p['candidates'][k]['legs']:
                self.assertNotIn('sold_right', leg)
                self.assertNotIn('observation_dates', leg)
                self.assertLessEqual(leg['quantity_tonnes'], abs(p['residual_tonnes'][leg['expiry']]) * .4)
        for key, replay in p['replays'].items():
            self.assertEqual(key, replay['decision_candidate'])
            self.assertEqual(replay['status'], 'COMPLETE')
            self.assertAlmostEqual(replay['incremental_net_pnl_cny'], replay['daily'][-1]['cumulative_incremental_net_pnl_cny'])

    def test_calibration_failure_has_no_synthetic_fallback(self):
        with patch.object(rc, '_fit_garch', side_effect=ValueError('历史收益率方差为零')):
            case = rc.build_riskcase_case(self.template, ROOT / 'RiskCase_data')
        self.assertNotIn('spot_garch', case['market'])
        case['policy']['max_coverage'] = 0
        result = mb.run_multibatch(case)
        self.assertEqual(result['market_model']['status'], 'UNAVAILABLE')
        self.assertEqual(result['profiles']['BASE']['comparison_ids'], ['BASELINE'])
        view = decision_view(result["profiles"]["BASE"], result["evaluation_protocol"])
        self.assertTrue(all(x["same"] and not x["positions"] for x in view["previews"]))

    def test_decision_view_is_read_only_and_uses_fixed_constraints(self):
        case = rc.build_riskcase_case(self.template, ROOT / 'RiskCase_data', garch=False)
        result = mb.run_multibatch(case, dynamic=False)
        profile, rules = result["profiles"]["BASE"], result["evaluation_protocol"]
        before = deepcopy(result)
        view = decision_view(profile, rules)
        self.assertEqual(result, before)
        self.assertEqual([[v["tonnes"] for v in rows] for rows in view["windows"].values()],
                         [[30, 20], [-40, -30, 20, 5]])
        self.assertEqual([(p["key"],p["eligible"],round(p["worst"],2)) for p in view["previews"]],
                         [("short_options",71,-442574.62),("liquidity",88,-503096.12),("premium",78,-728363.07)])
        self.assertTrue(all(p["reasons"] and not p["same"] for p in view["previews"]))
        self.assertIsNone(decision_view(profile, {}))
        policy = dict(rules, allow_short_options=False, incremental_liquidity_budget_cny=600000,
                      premium_budget_cny=199999)
        self.assertEqual(decision_view(profile,policy)["previews"], [])
        profile["business_legs"][-1]["sensitivity_tonnes"] += 1
        with self.assertRaisesRegex(ValueError, "净敞口"):
            decision_view(profile, rules)

    def test_limits_and_quantity_grid(self):
        rules = sc.protocol(self.template['policy'], ['FLAT', 'UP'])
        self.assertEqual(sc.quantities(-45, 30, rules), [11, 22, 30])
        self.assertEqual(sc.quantities(50, 100, dict(rules, max_coverage=.58)), [12, 25, 29])
        for value in (1.1, -1, True, float('nan')):
            with self.assertRaises(ValueError):
                sc.protocol(dict(self.template['policy'], max_coverage=value), ['FLAT', 'UP'])
        with self.assertRaises(ValueError):
            sc.protocol(self.template['policy'], ['FLAT'])

    def test_budgets_at_limit_and_one_cent_over(self):
        policy = self.template['policy']
        funds = policy['incremental_liquidity_budget_cny']
        rules = sc.protocol(policy, ['FLAT', 'UP'])
        for diff in (0, .01):
            legs = [dict(premium=policy['premium_budget_cny'] + diff, quantity_tonnes=1)]
            row = sc.assess(legs, {'FLAT': (0, 0, 0), 'UP': (0, 0, funds + diff)}, {'FLAT': 1, 'UP': -2}, rules)
            self.assertEqual(len(row['issues']), 2 if diff else 0)
            self.assertEqual(row['max_loss_cny'], 2)
            self.assertEqual(row['worst_target_gap_cny'], policy['minimum_contribution_cny'] + 2)
