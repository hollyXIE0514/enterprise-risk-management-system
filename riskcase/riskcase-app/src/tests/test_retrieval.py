# src/tests/test_retrieval.py
import numpy as np
import pytest

from src.lib.retrieval import retrieve, route_question


@pytest.fixture(autouse=True)
def _no_real_embed(monkeypatch):
    # 向量路不真调 ollama：嵌入替换为非零确定性桩（零向量无余弦意义）
    monkeypatch.setattr("src.lib.retrieval._embed", lambda text: [0.1] * 1024)


def _handle(rows_spec: list[tuple[str, str]], dim: int = 1024) -> dict:
    """伪造 vstore 句柄：rows_spec = [(source_id, company_id), ...]；
    行向量取归一化 [0.1]*dim（与嵌入桩同向 → 相似度并列、按行序返回）。"""
    rows = [{"text": f"公告块{i}",
             "source_id": sid,
             "company_id": cid,
             "filename": "a.pdf",
             "pages": "1-1",
             "chunk_id": sid} for i, (sid, cid) in enumerate(rows_spec)]
    m = np.tile(np.asarray([0.1] * dim, dtype=np.float32), (len(rows), 1))
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    return {"matrix": m, "rows": rows}


def test_route_classes():
    assert route_question("万润和裕能像不像") == "similarity"
    assert route_question("碳酸锂价格涨了怎么办") == "market"
    assert route_question("万润的期末覆盖率是多少") == "hedge"
    assert route_question("德方纳米的主营是什么") == "profile"
    assert route_question("帮我看看这个案例") == "general"


def test_structured_retrieve_hits_company(store):
    hits = retrieve("万润的期末覆盖率是多少", store)
    assert any("688275" in h["source_id"] for h in hits)
    assert any(("覆盖率" in h["text"]) or ("名义" in h["text"]) for h in hits)


def test_vector_path_passthrough(store):
    handle = _handle([("announcements:301358.SZ:a.pdf#chunk1", "301358.SZ")])
    hits = retrieve("套保额度", store, collection=handle)
    assert any(h["source_id"] == "announcements:301358.SZ:a.pdf#chunk1" for h in hits)


# ---- 以下为 Controller 裁定条款的绑定测试 ----


def test_vector_filters_by_locked_company(store):
    # 裁定 4：识别出公司必须过滤（万润语料占 92% 块数）。10 行 = 6 万润 + 4 裕能；
    # profile 问法锁定万润 → announcements 命中只应出现万润
    rows = [(f"announcements:688275.SH:a.pdf#chunk{i}", "688275.SH") for i in range(6)]
    rows += [(f"announcements:301358.SZ:b.pdf#chunk{i}", "301358.SZ") for i in range(4)]
    handle = _handle(rows)
    hits = retrieve("万润的档案", store, collection=handle)
    ann = [h for h in hits if h["source_type"] == "announcements"]
    assert ann and all("688275" in h["source_id"] for h in ann)


def test_vector_unfiltered_without_company(store):
    # 裁定 4：未识别公司 → 全库查询不过滤
    rows = [("announcements:688275.SH:a.pdf#chunk0", "688275.SH")]
    handle = _handle(rows)
    hits = retrieve("套保额度", store, collection=handle)
    assert any(h["source_id"] == "announcements:688275.SH:a.pdf#chunk0" for h in hits)


def test_quota_structured_first(store):
    # 裁定（2026-12-01 修订）：双路合并按路配额 结构化 ≤5 / 向量 ≤3，总量 ≤8；
    # 结构化路优先保留。profile 结构化仅 1 条，向量路补满自身 3 条配额
    rows = [(f"announcements:300769.SZ:a.pdf#chunk{i}", "300769.SZ") for i in range(10)]
    handle = _handle(rows)
    hits = retrieve("德方纳米的主营是什么", store, collection=handle)
    assert len(hits) == 4
    assert hits[0]["source_id"] == "companies:300769.SZ"
    assert hits[0]["source_type"] == "companies"
    assert sum(1 for h in hits if h["source_type"] == "announcements") == 3  # 向量路配额 3


def test_quota_keeps_vector_slots_when_structured_full(store):
    # 裁定修订动机：hedge 结构化 8 条占满也不再挤空向量路——覆盖率答案保住公告语境
    rows = [(f"announcements:688275.SH:a.pdf#chunk{i}", "688275.SH") for i in range(3)]
    handle = _handle(rows)
    hits = retrieve("万润的期末覆盖率是多少", store, collection=handle)
    assert len(hits) == 8
    # 排序裁定（2026-12-03 三分）：hedge 路附注行在前（套保专项是主资料）
    assert hits[0]["source_id"] == "deriv_notes:688275.SH:2025"
    assert [h["source_type"] for h in hits[:5]] == ["deriv_notes", "deriv_notes", "deriv_notes", "financials", "financials"]
    assert all(h["source_type"] == "announcements" for h in hits[5:])
    assert sum(1 for h in hits if h["source_type"] == "announcements") == 3


def test_single_path_structured_keeps_cap8(store):
    # 路配额只约束双路合并：collection=None 仅结构化路时仍受 brief 总量上限 8
    hits = retrieve("万润的期末覆盖率是多少", store)
    assert len(hits) == 8
    assert all(h["source_type"] in ("deriv_notes", "financials") for h in hits)


def test_multi_company_both_fetched(store):
    # 裁定 2：多家命中全部锁定，两家片段都取回
    hits = retrieve("万润和裕能像不像", store)
    ids = " ".join(h["source_id"] for h in hits)
    assert "688275" in ids and "301358" in ids


def test_route_precedence_similarity_over_hedge(store):
    # 裁定 1：匹配顺序 similarity → market → hedge → profile → general，先匹配先得
    assert route_question("万润和裕能像不像，覆盖率差多少") == "similarity"


def test_no_company_yields_gap_hit(store):
    # brief Step 3：未识别公司 → 空 + 缺口提示（用一条 gap 型 hit 表达）
    hits = retrieve("这个案例的教训是什么", store)
    assert len(hits) == 1
    assert hits[0]["source_type"] == "gap"


def test_market_route_has_no_structured_rows(store):
    # 裁定 3：market 类 v1 库无行情表 → 结构化返回空，缺口由上层计算声明（裁定 3）
    hits = retrieve("碳酸锂价格涨了怎么办", store, collection=None)
    assert hits == []


def test_hit_shape_is_exact(store):
    # hit 结构恒为 {text, source_id, source_type}
    hits = retrieve("万润的期末覆盖率是多少", store)
    assert hits and all(set(h) == {"text", "source_id", "source_type"} for h in hits)
    assert hits[0]["source_id"] == "deriv_notes:688275.SH:2025"


def test_vector_failure_keeps_structured_hits(store, monkeypatch):
    """向量路降级（2026-12-03 负责人实测反馈）：Ollama 挂掉只丢向量路，
    结构化结果保留 + 附降级 gap 说明。"""
    import src.lib.retrieval as rmod

    def boom(*args, **kwargs):
        raise RuntimeError("Connection refused")

    monkeypatch.setattr(rmod, "_vector_hits", boom)
    hits = rmod.retrieve("万润的期末覆盖率是多少", store, collection=object())
    assert any(h["source_id"].startswith(("financials:", "deriv_notes:",
                                          "companies:")) for h in hits)
    assert any(h["source_id"] == "gap:vector_degraded" for h in hits)
