# src/tests/test_data_consistency.py
import math

def test_schema_and_source_ids(store):
    for table in ("financials", "deriv_notes", "announcements"):
        for rec in store[table]:
            assert rec["company_id"] and rec["source_type"]
    for rec in store["financials"] + store["deriv_notes"]:
        assert rec.get("source_ids"), f"{rec['company_id']}{rec.get('year')} 缺 source_ids"

def test_yu_2025_anchor(store):
    # 选样文档 §7 真实值：裕能 2025 期末覆盖率 0.4%、换手覆盖率 4.2%
    cost = next(r for r in store["financials"] if r["company_id"] == "301358.SZ" and r["year"] == 2025)
    note = next(r for r in store["deriv_notes"] if r["company_id"] == "301358.SZ" and r["year"] == 2025)
    c1 = note["notional_end_100m"] / cost["cost_total_100m"]
    c2 = note["notional_purchased_100m"] / cost["cost_total_100m"]
    assert abs(c1 - 0.004) < 0.001 and abs(c2 - 0.042) < 0.005

def test_wanrun_2023_notes_not_applicable(store):
    recs = [r for r in store["deriv_notes"] if r["company_id"] == "688275.SH"]
    y2023 = [r for r in recs if r["year"] == 2023]
    assert y2023 and (y2023[0]["note"].find("不适用") >= 0 or y2023[0]["zero_disclosed"])

def test_unique_keys(store):
    # 唯一性回归护栏：companies.json 曾因转录脚本幂等 bug 重复 4 份而测试未红
    assert len({c["company_id"] for c in store["companies"]}) == len(store["companies"]), "companies 存在重复 company_id"
    for table, keyfn in (
        ("financials", lambda r: (r["company_id"], r["year"])),
        ("deriv_notes", lambda r: (r["company_id"], r["year"])),
        ("announcements", lambda r: (r["company_id"], r["filename"])),
    ):
        keys = [keyfn(r) for r in store[table]]
        assert len(set(keys)) == len(keys), f"{table} 存在重复键 {keyfn}"
