"""REPLAY 缓存测试：缓存键确定性 + 重放模式只读缓存。"""

from deriv_report.claims import builder
from deriv_report.claims.builder import _build_chapter_prompt, _cache_key
from deriv_report.store.mongo import get_db


def test_cache_key_deterministic():
    assert _cache_key("a", "m") == _cache_key("a", "m")
    assert _cache_key("a", "m") != _cache_key("b", "m")


def test_replay_reads_cache(monkeypatch):
    monkeypatch.setattr(builder.settings, "DEEPSEEK_API_KEY", "dummy-key")
    monkeypatch.setenv("REPLAY_MODE", "true")

    wg = {
        "sections": ["S01"],
        "field_catalog": {"mr": {}, "fact": []},
        "chapter_guide": {"S01": {"title": "执行摘要", "question": "q", "sections": ["a"]}},
        "de_ai_rules": "规则",
    }
    key = _cache_key(_build_chapter_prompt(wg, "S01"), builder.settings.DEEPSEEK_MODEL)

    db = get_db()
    db["dr_llm_cache"].update_one(
        {"prompt_hash": key},
        {"$set": {"prompt_hash": key, "claims": [{"claim_id": "CACHED-1"}]}},
        upsert=True,
    )

    claims = builder.build_claims_with_llm(wg)
    assert claims == [{"claim_id": "CACHED-1"}]
