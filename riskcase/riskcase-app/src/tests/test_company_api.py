# src/tests/test_company_api.py
"""企业视图端点测试：/api/companies、/api/company/{id}、analyze.scatter。"""
import pytest
from fastapi.testclient import TestClient

from src.lib import api, auth

ADMIN = {"username": "admin", "password": "rc-admin-2026"}

COMPANY_REAL = {
    "company_id": "301358.SZ", "company_name": "湖南裕能新能源电池材料股份有限公司",
    "commodity": "碳酸锂", "direction_code": "INPUT_COST",
    "main_business": "磷酸盐正极材料", "period": "2025", "source_type": "REAL",
    "indicators": {"A4_lithium_dependence": "主原料", "B1_lithium_cost_ratio": None,
                   "B2_revenue_100m": 346.247683, "B3_procurement_mode": None,
                   "C3_futures_ratio": None, "C4_years_disclosed": 3,
                   "C4_years_required": 3, "D1_debt_ratio": 0.6689,
                   "D2_gross_margin": 0.0915, "D3_ocf_to_revenue": -0.044665,
                   "E1_price_percentile": 0.186, "E2_vol_percentile": 0.176,
                   "E3_basis_rate": -0.04},
    "data_gaps": ["B1_lithium_cost_ratio：年报成本构成未入库，置 null"],
}
COMPANY_DEMO = {
    "company_id": "300769.SZ", "company_name": "深圳市德方纳米科技股份有限公司",
    "commodity": "碳酸锂", "direction_code": "INPUT_COST",
    "main_business": "锂电材料", "period": "2025", "source_type": "DEMO_ASSUMPTION",
    "indicators": {"A4_lithium_dependence": "主原料", "B1_lithium_cost_ratio": 0.42,
                   "B2_revenue_100m": 118.0, "D1_debt_ratio": 0.5,
                   "D2_gross_margin": 0.2, "D3_ocf_to_revenue": 0.05},
    "derived_check": {"C1_end_coverage": 0.0598, "C2_turnover_coverage": 0.2056,
                      "red_line_note": "带内"},
    "data_gaps": [],
}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    auth.ensure_users()
    api._STATE["store"] = {"companies": [COMPANY_REAL, COMPANY_DEMO],
                           "financials": [], "deriv_notes": [],
                           "announcements": [],
                           "market_reference": {"as_of": "2025",
                                                "E1_price_percentile": 0.2,
                                                "E2_vol_percentile": 0.2,
                                                "E3_basis_rate": -0.04},
                           "match_results": []}
    api._STATE["collection"] = None
    api._STATE["user_docs"] = {}
    # v36：analyze 会写历史存档——隔离到 tmp，不污染真实 data/analysis_history/
    api._STATE["history_dir"] = str(tmp_path / "analysis_history")
    yield TestClient(api.app, raise_server_exceptions=False)
    api._STATE.pop("history_dir", None)


def _auth(client) -> dict:
    r = client.post("/api/login", json=ADMIN)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_company_endpoints_require_login(client):
    assert client.get("/api/companies").status_code == 401
    assert client.get("/api/company/301358.SZ").status_code == 401


def test_companies_list(client):
    h = _auth(client)
    r = client.get("/api/companies", headers=h)
    assert r.status_code == 200
    companies = r.json()["companies"]
    assert len(companies) == 2
    demo = next(c for c in companies if c["company_id"] == "300769.SZ")
    assert demo["c1"] == pytest.approx(0.0598)
    assert demo["red_line_status"] == "clear"  # 0.0598∈(1%,150%) 且 0.2056∈(2%,300%)
    assert demo["source_type"] == "DEMO_ASSUMPTION"


def test_company_detail(client):
    h = _auth(client)
    r = client.get("/api/company/301358.SZ", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["source_type"] == "REAL"
    assert body["metrics"]["gross_margin"] == pytest.approx(0.0915)
    assert "B1_lithium_cost_ratio：年报成本构成未入库，置 null" in body["data_gaps"]
    # 相似企业：自匹配剔除，包含另一家
    ids = [s["company_id"] for s in body["similar"]]
    assert "301358.SZ" not in ids
    assert "300769.SZ" in ids


def test_company_detail_demo_declaration(client):
    h = _auth(client)
    r = client.get("/api/company/300769.SZ", headers=h)
    assert r.status_code == 200
    assert any("DEMO_ASSUMPTION" in g or "仿真" in g for g in r.json()["data_gaps"])


def test_company_detail_404(client):
    h = _auth(client)
    assert client.get("/api/company/999999.SZ", headers=h).status_code == 404


def test_analyze_scatter_target_dot(client, monkeypatch):
    # CompanyForm 必填字段与 test_api.FIELDS 对齐，缺字段会被 422/400 拒收
    fields = {"company_id": "300207.SZ", "company_name": "欣旺达电子股份有限公司",
              "main_business": "消费类锂离子电池模组研发制造", "direction": "买入",
              "lithium_dependence": "主原料", "lithium_cost_ratio": 0.35,
              "revenue_100m": 130.0, "cost_total_100m": 120.0,
              "procurement_mode": "混合", "notional_end_100m": 5.0,
              "notional_purchased_100m": 20.0, "futures_ratio": 0.85,
              "hedge_years_disclosed": 3, "hedge_years_required": 3,
              "debt_ratio": 0.58, "gross_margin": 0.10, "ocf_to_revenue": 0.05,
              "as_of": "2025"}
    fake = {"exposure": {"company_name": "欣旺达", "company_id": "300207.SZ",
                         "as_of": "2025", "commodity": "碳酸锂", "direction": "买入",
                         "direction_code": "INPUT_COST", "c1": 0.0417, "c2": 0.1667,
                         "red_line_status": "clear"},
            "matches": [], "referenceable": [], "not_referenceable": [],
            "background": [], "advice": "", "data_gaps": []}
    monkeypatch.setattr(api.analyze, "run_analysis",
                        lambda form, store, llm=None, audience="analyst",
                        extra_docs=None: dict(fake))
    h = _auth(client)
    r = client.post("/api/analyze", json={"audience": "analyst", "fields": fields},
                    headers=h)
    assert r.status_code == 200, r.text
    scatter = r.json()["scatter"]
    assert len(scatter) == 1
    assert scatter[0]["adoption"] == "target"
    assert scatter[0]["c1"] == pytest.approx(0.0417)
