"""Mathematical and failure-mode tests. No business records or new quotes are ingested."""
from copy import deepcopy
from math import exp, sqrt
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.app.derivative import pricing_ensemble as p
from backend.app.derivative import simulation_multibatch as m
from backend.app.derivative.model_robustness import compare_rankings
from backend.app.derivative.pricing_validation import market_errors


class ReviewTests(unittest.TestCase):
    factors = dict(forward=100., annual_rate=.02, volatility=.32, expiry_years=.25)

    def test_atm_match_and_symmetric_collar(self):
        f = self.factors
        vol, atm = p.normal_scale(f)
        self.assertGreater(vol, 30)
        self.assertAlmostEqual(p._plain(f,'CALL',100.,False,vol)['price'],atm)
        self.assertAlmostEqual(p._plain(f,'CALL',105.,False,vol)['price'],
                               p._plain(f,'PUT',95.,False,vol)['price'])
        self.assertNotAlmostEqual(p._plain(f,'CALL',105.,False)['price'],
                                  p._plain(f,'PUT',95.,False)['price'])
        self.assertEqual(p.priced_offer({},[1.,.2],.5)['premium'],1.5)

    def test_american_grid_reduces_to_european_at_zero_rate(self):
        f = dict(self.factors, annual_rate=0.)
        for right in ('CALL','PUT'):
            expected = p.price_bachelier(100,100,30,.25,1.,right)
            for tri in (False,True):
                self.assertAlmostEqual(p._normal_american(f,30,100,right,400,tri),expected,delta=.01)
            self.assertEqual(p._normal_american(f,0,90,right,20),10 if right=='CALL' else 0)

    def test_normal_observations_and_barrier_equal_touch(self):
        q = dict(product='OTC_ASIAN_CALL', expiry='2026-01-03', observation_dates=['2026-01-02','2026-01-03'],
                 strike_cny_per_tonne=100.,right='CALL')
        f = dict(self.factors, expiry_years=2/365)
        a = p._normal_path(q,f,30.)
        expected = p.price_bachelier(100,100,30*sqrt(1.25/365),1.,exp(-.02*2/365),'CALL')
        self.assertAlmostEqual(a['price'],expected)
        q.update(product='OTC_BARRIER_CALL',barrier_type='UP_IN',barrier_cny_per_tonne=100.,
                 strike_cny_per_tonne=90.,touch_rule='AT_OR_BEYOND')
        self.assertAlmostEqual(p._normal_path(q,f,0)['price'],10*exp(-.02*2/365))

    def test_error_gates_and_near_zero(self):
        self.assertIsNone(p.dispersion([9]))
        self.assertIsNone(p.dispersion([-1,1])['relative'])
        self.assertIsNone(p.dispersion([0,30])['relative'])
        self.assertEqual(p.dispersion([9,11])['std'],1)
        for v in (float('nan'),float('inf'),-1,12):
            with self.assertRaises(ValueError):
                p._check(v,10,.1)
        with self.assertRaises(ValueError):
            p._simulation_check(self.factors,2.,2.,.8,.8)
        with self.assertRaises(ValueError):
            p._check(1.,1.,.1,coarse=1.5)

    def test_integral_agrees_with_terminal_normal_truncated_moment(self):
        f = self.factors
        q = dict(strike_cny_per_tonne=100., expiry='2026-06-01', observation_dates=['2026-06-01'],
                 touch_rule='AT_OR_BEYOND')
        # E[X 1{X>h}] = scale * phi(h/scale) for centred Gaussian X.
        scale = 30*sqrt(f['expiry_years'])
        expected = exp(-.02*.25)*scale*exp(-.5*(10/scale)**2)/sqrt(2*p.pi)
        for right,kind,barrier in [('CALL','UP_IN',110),('PUT','DOWN_IN',90)]:
            q.update(right=right,barrier_type=kind,barrier_cny_per_tonne=barrier)
            self.assertAlmostEqual(p.barrier_integral(q,f,30.)['price'],expected,places=7)
            self.assertEqual(p.barrier_integral(q,f,0.)['price'],0)
        with self.assertRaises(ValueError):
            p.barrier_integral(dict(q,touch_rule='STRICT'),f,30.)

    def test_one_failed_branch_cannot_select_an_unverified_fallback(self):
        case = json.loads((Path(__file__).resolve().parents[2]/'仿真数据/湖南裕能业务原型_v2.json').read_bytes())
        series = m._keyed(case['quotes']['series'])
        terms = {k:v for k,v in m._quote_terms(case,series).items() if v['product'] in ('FUTURE','OTC_COLLAR')}
        registry = m.pricing_routes(case,series,terms,m._digest(case))
        with patch.object(p,'_plain',side_effect=ValueError('failed')):
            quotes, alt, audit = p.evaluate_book(case,series,terms,registry)
        self.assertFalse(alt)
        self.assertEqual({q['product'] for q in quotes.values()},{'FUTURE'})
        for k in set(terms)-set(quotes):
            self.assertEqual(audit[k]['status'],'VALUATION_SUSPENDED')
            self.assertIsNone(audit[k]['selected'])
        with patch.object(p,'normal_scale',side_effect=ValueError('no calibration')):
            quotes, alt, audit = p.evaluate_book(case,series,terms,registry)
        self.assertFalse(alt)
        self.assertEqual(set(terms),set(quotes))
        self.assertEqual({q['status'] for q in audit.values()},{'SINGLE_MODEL_ONLY','NOT_APPLICABLE'})

    def test_rank_correlation_uses_only_shared_portfolios(self):
        def run(order):
            return dict(candidates=dict.fromkeys('abcd'),ranking=list(order),perspectives={'protection':order[0]})
        r = compare_rankings(run('abc'),run('dca'))
        self.assertEqual((r['added'],r['removed'],r['spearman']),(['d'],['b'],-1))
        self.assertEqual(r['switched'],['protection'])
        self.assertIsNone(compare_rankings(run('a'),run('a'))['spearman'])


class MarketErrorTests(unittest.TestCase):
    # Unit-only fixtures to check arithmetic and validation; never enter the simulator.
    def setUp(self):
        self.rows = [dict(source_type='INDEPENDENT_MARKET',verified_match=True,allowed_for_validation=True,
                          split='HOLDOUT',unit='CNY/tonne',quote_id=k,bid=9,ask=11,estimates={'a':a,'b':10})
                     for k,a in (('x',9),('y',13))]

    def score(self,rows):
        return market_errors(rows,['a','b'],calibration_ids=['fit'],minimum_count=2)

    def test_common_holdout(self):
        scores = self.score(self.rows)['metrics']
        self.assertEqual(scores['a'],dict(rmse=sqrt(5),mae=2,bias=1,coverage=.5))
        self.assertEqual(scores['b']['rmse'],0)
        self.assertIsNone(self.score([])['metrics'])
        self.assertEqual(self.score(self.rows[:1])['status'],'INSUFFICIENT_SAMPLE')

    def test_reject_leakage_and_incomparable_marks(self):
        for update in (dict(quote_id='fit'),dict(quote_id='x'),dict(verified_match=False),
                       dict(allowed_for_validation=False),dict(split='TRAIN'),dict(source_type='SYNTHETIC'),
                       dict(bid=12),dict(unit='USD'),dict(estimates={'a':1})):
            rows = deepcopy(self.rows)
            rows[1].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.score(rows)
