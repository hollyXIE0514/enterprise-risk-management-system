"""Independent numerical limits and admission checks for the synthetic scenarios."""
import json
import unittest
from copy import deepcopy
from math import exp, expm1, factorial, sqrt
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.app.derivative import simulation_multibatch as mb
from backend.app.derivative import pricing_scenarios as s, pricing_extensions as ext
from backend.app.derivative.pricing_ensemble import evaluate_book, BASE, NORMAL


class ShapeTests(unittest.TestCase):
    f = dict(forward=100., expiry_years=.18, volatility=.42, annual_rate=.02, as_of='2026-06-22')

    def fit(self, model):
        return s.fit(model,tuple(sorted(self.f.items())),'2026-09')

    def test_fourier_parity_and_independent_paths(self):
        f = self.f
        t = f['expiry_years']
        for model in ('HESTON','MERTON','BATES'):
            with self.subTest(model=model):
                p, target = self.fit(model)
                call, put = [s.fourier(model,p,f,110.,r,True) for r in ('CALL','PUT')]
                self.assertAlmostEqual(call-put, -10*exp(-.02*t),places=6)
                self.assertAlmostEqual(s.fourier(model,p,f,100.,'CALL'), target, places=6)
                paths = s.paths(model,p,t,[t],49152,64,1087)[0]
                payoff = exp(-.02*t)*np.maximum(100*paths-110,0.)
                self.assertLess(abs(call-payoff.mean()),4*payoff.std()/sqrt(len(paths)))

    def test_poisson_mixture_independent_of_fourier(self):
        p, _ = self.fit('MERTON')
        t = self.f['expiry_years']
        lam, mu, var = p['intensity']*t, p['jump_mean'], p['jump_sd']**2
        ref = 0.
        for k in range(18):
            forward = 100.*exp(-lam*expm1(mu+var/2)+k*(mu+var/2))
            vol = sqrt(p['diffusion']**2+k*var/t)
            ref += exp(-lam)*lam**k/factorial(k)*s.black(dict(self.f,forward=forward),95.,'PUT',vol)
        self.assertAlmostEqual(ref,s.fourier('MERTON',p,self.f,95.,'PUT'),places=6)

    def test_early_exercise_and_european_limit(self):
        f = dict(self.f,annual_rate=0.)
        for model in ('SCHWARTZ_SMITH','DUPIRE'):
            p, _ = self.fit(model)
            expected = (s.mixture(f,104.,'PUT',p) if model=='DUPIRE' else s.black(f,104.,'PUT',.42))
            self.assertAlmostEqual(s.american(model,p,f,104.,'PUT',320),expected,delta=.025)
            self.assertGreaterEqual(s.american(model,p,self.f,145.,'PUT',200),45.)
        t=f['expiry_years']
        p,_=self.fit('SCHWARTZ_SMITH')
        self.assertAlmostEqual(s.ss_variance(p,0,.1)+s.ss_variance(p,.1,t),t*.42**2)
        self.assertLess(s.ss_variance(p,0,t/2),s.ss_variance(p,t/2,t))
        with self.assertRaises(ValueError):
            s.fit('SCHWARTZ_SMITH',tuple(sorted(self.f.items())),'2026-07')

    def test_discrete_touch_at_equality_and_both_directions(self):
        for sign, right in ((1,'CALL'),(-1,'PUT')):
            q = dict(right=right,strike_cny_per_tonne=100.,barrier_type='UP_IN' if sign==1 else 'DOWN_IN',
                     barrier_cny_per_tonne=100+sign*25)
            samples=np.array([[1+sign*.25,1.],[1+sign*.125,1+sign*.125]])
            streams=[np.tile(samples,(1,n)) for n in (12288,6144)]
            check=s.path_check(q,dict(self.f,annual_rate=0.),streams,12.5)
            self.assertAlmostEqual(check['price'],6.25)


class AdmissionTests(unittest.TestCase):
    def test_synthetic_scope_failure_isolation_and_price_integrity(self):
        case=json.loads((Path(__file__).resolve().parents[2]/'仿真数据/湖南裕能业务原型_v2.json').read_bytes())
        series=mb._keyed(case['quotes']['series'])
        quotes=mb._quote_terms(case,series)
        routes=mb.pricing_routes(case,series,quotes,mb._digest(case))
        terms={k:v for k,v in quotes.items() if v['product']=='OTC_COLLAR'}
        _,_,records=evaluate_book(case,series,terms,routes)
        before=deepcopy(records)
        with self.assertRaises(ValueError):
            ext.extend(dict(case,classification='PRODUCTION'),records)
        fit = s.fit
        def broken(model,*args):
            if model=='BATES':
                raise ValueError('fit rejected')
            return fit(model,*args)
        with patch.object(ext,'fit',broken):
            ext.extend(case,records)
        for key,r in records.items():
            self.assertEqual(r['excluded']['BATES'],'fit rejected')
            self.assertEqual(r['selected'],BASE)
            self.assertEqual(set(r['models']),{BASE,NORMAL,'HESTON','MERTON','BLACK_SMILE'})
            self.assertEqual(r['models'][BASE],before[key]['models'][BASE])
            self.assertAlmostEqual(r['dispersion']['min'],min(x['net'] for x in r['models'].values()))
            for m in r['models'].values():
                self.assertAlmostEqual(m['net'],m['legs'][0]['price']-m['legs'][1]['price'])
