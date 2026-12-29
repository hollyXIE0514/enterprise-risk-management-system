"""Small, deterministic probes for the signed window calculations."""
import unittest

from backend.app.derivative.dynamic_risk import WindowRisk, _summary, _unit


class WindowRiskTest(unittest.TestCase):
    def setUp(self):
        self.end = "2026-08-03"
        self.future = dict(product="FUTURE", expiry=self.end, quote_id="Q", direction=-1, quantity_tonnes=10)
        self.market = {"A":dict(hedge_end=self.end,forward=1000,observations=["2026-07-01",self.end])}
        self.ledger = [dict(price_basis="SPOT", sensitivity_tonnes=20,dates=["2026-07-01",self.end]),
                       dict(price_basis="A", sensitivity_tonnes=-5,dates=[self.end])]
        self.book = WindowRisk(dict(as_of="2026-06-01",quotes=dict(implied_volatility=.2,annual_funding_rate=.02)),
                               self.market,{self.end:15},self.ledger)

    def test_fixed_quantity_existing_once_and_elapsed_fixings(self):
        row = dict(legs=[self.future])
        contract = dict(legs=[dict(offer_id="Q",greeks={g:dict(position=v) for g,v in
                                    dict(delta=-10,gamma=0,vega=0).items()})])
        risk = self.book.evaluate(row,contract)[self.end]
        self.assertEqual({p["net"] for p in risk["points"]},{5})
        self.assertEqual(risk["checkpoint"]["before"],5)
        self.assertEqual(risk["checkpoint"]["points"][1]["net"],-5)
        sized = dict(legs=[dict(self.future,quantity_tonnes=3)])
        self.assertEqual(self.book.evaluate(sized)[self.end]["current"]["net"],12)
        self.assertEqual(self.book.evaluate(dict(legs=[]))[self.end]["current"]["net"],15)
        with self.assertRaisesRegex(ValueError,"中心值"):
            self.book.evaluate(sized,contract)
        with self.assertRaisesRegex(ValueError,"一个结构"):
            self.book.evaluate(dict(legs=[self.future]*2))

    def test_collar_is_long_minus_short_and_zero_vol_is_missing(self):
        factors = dict(forward=100,expiry_years=.4,annual_rate=.02,volatility=.25)
        buy = dict(product="OTC_COLLAR",exercise_style="EUROPEAN",right="CALL",strike_cny_per_tonne=110)
        sell = dict(buy,right="PUT",strike_cny_per_tonne=90)
        collar = dict(buy,sold_right="PUT",sold_strike=90)
        for metric,value in _unit(collar,factors,()).items():
            self.assertAlmostEqual(value,_unit(buy,factors,())[metric]-_unit(sell,factors,())[metric])
        self.assertIsNone(_unit(collar,dict(factors,volatility=0),())["delta"])

    def test_adverse_is_not_maximum_absolute_across_all_directions(self):
        def point(move, net, vol=0):
            return dict(move=move,vol_pp=vol,net=net,delta=net,gamma=None,vega=0)
        result = _summary([point(0,-4),point(-10,-12),point(10,2),point(10,None,5)],-10)
        self.assertEqual(result["worst"]["net"],-12)
        self.assertEqual(result["adverse"]["net"],2)
        self.assertEqual(result["missing"],dict(delta=1,gamma=4,vega=0))
        self.assertEqual((result["reversals"],result["amplified"]),(1,1))
