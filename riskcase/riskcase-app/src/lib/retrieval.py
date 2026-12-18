"""规则路由与两路检索（Task 8，问答流 qa 的检索层）。

- 结构化路：route_question() 按关键词表定路由类别（similarity → market →
  hedge → profile → general，先匹配先得）；问题中识别公司（公司全名 /
  证券代码前 6 位 / 公司名连续片段，多家命中全部锁定，歧义由上层处理）
  → 按 route 取该公司在 companies / financials / deriv_notes / announcements
  表的行，渲染成一行键值可读文本。market 类 v1 案例库无行情表，结构化
  返回空，缺口由上层计算声明。
- 向量路：识别出公司 → collection.query 按 company_id 过滤（$in；万润语料
  占全库 92% 块数，不过滤则 top-k 全落别家供货合同段）；未识别公司 →
  全库查询不过滤。cosine 距离只用于 chroma 内部排序（越小越近），检索层
  不做任何阈值截断，top-k 原样交上层——相似度框架分档阈值（0.75/0.55/0.35）
  与距离数值域（0~2）不通用，严禁混用。

两路 hit 结构统一 {text, source_id, source_type}，source_id 形如
`financials:688275.SH:2025` / `announcements:688275.SH:文件名#chunk3`；
按 source_id 去重（结构化路优先保留）。双路合并按路配额——结构化 ≤5、
向量 ≤3、总量 ≤8（2026-12-01 控制器裁定修订：防止结构化 8 条占满把公告
语境挤空）；仅结构化路（collection=None）时没有可保全的语境位，不受路
配额约束，仍受总量上限 8（brief 硬规定）。

渲染纪律：数值一律原样呈现，不做任何换算（比率不乘 100，避免造出库中
不存在的数字破坏上游数字一致性核验）；仅对 *_100m 字段标注单位「亿元」、
对 float 显示层抹去二进制尾差（round 6 位）；null 渲染为「未披露
（null）」，禁止填 0。
"""
MAX_HITS = 8          # 检索总量上限（brief 硬规定，单路/双路都受限）
STRUCTURED_QUOTA = 5  # 双路合并时结构化路配额（2026-12-01 控制器裁定修订）
VECTOR_QUOTA = 3      # 双路合并时向量路配额（给公告语境留位，同上）

# 关键词表与匹配顺序按 brief，逐条绑定（先匹配先得）
_ROUTE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("similarity", ("相似", "可比", "参照", "像不像")),
    ("market", ("行情", "价格", "涨", "跌")),
    ("hedge", ("覆盖率", "套保", "期货", "名义", "额度")),
    ("profile", ("主营", "全称", "证券代码", "档案")),
)

# 公司名去掉企业组织后缀再找片段，避免「股份」「公司」这类通用词误锁三家公司
_CORP_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司", "公司")

_FIELD_LABELS = {
    "revenue_100m": "营业收入",
    "cost_total_100m": "营业总成本",
    "gross_margin": "销售毛利率",
    "debt_ratio": "资产负债率",
    "ocf_to_revenue": "经营现金流/营业收入",
    "notional_end_100m": "期末名义金额",
    "notional_purchased_100m": "报告期内购入名义金额",
    "futures_ratio": "期货占比",
    "main_business": "主营",
    "commodity": "商品",
    "direction_code": "套保方向",
    "period": "期间",
    "source_type": "数据类型",
}

_FIN_FIELDS = ("revenue_100m", "cost_total_100m", "gross_margin", "debt_ratio", "ocf_to_revenue")
_DERIV_FIELDS = ("notional_end_100m", "notional_purchased_100m", "futures_ratio")
_COMPANY_FIELDS = ("main_business", "commodity", "direction_code", "period", "source_type")


def route_question(q: str) -> str:
    """关键词表定路由类别：similarity → market → hedge → profile → general。"""
    for route, words in _ROUTE_KEYWORDS:
        if any(w in q for w in words):
            return route
    return "general"


def _fmt(field: str, value) -> str:
    """键值可读形态：null → 未披露（null）；*_100m 标注亿元；数值原样（float 抹尾差）。"""
    if value is None:
        return "未披露（null）"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        num = round(value, 6) if isinstance(value, float) else value
        return f"{num} 亿元" if field.endswith("_100m") else str(num)
    return str(value)


def _company_stem(name: str) -> str:
    for suffix in _CORP_SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _name_fragment_hit(stem: str, q: str) -> bool:
    """公司全名未整体出现时，其去后缀公司名中任一 ≥2 字连续片段出现在问题里即视为提到。

    「万润」「裕能」「德方纳米」这类简称是提问常态，而 companies.json 只存全名
    （brief 逐字测试即以「万润」提问）；多家同时命中就全部锁定，歧义由上层处理。
    """
    n = len(stem)
    return any(stem[i:j] in q for i in range(n) for j in range(i + 2, n + 1))


def _match_companies(q: str, companies: list[dict]) -> list[dict]:
    """识别问题中的公司：证券代码前 6 位 / 公司全名 / 公司名连续片段（≥2 字）。"""
    matched = []
    for c in companies:
        cid = str(c.get("company_id") or "")
        name = str(c.get("company_name") or "")
        code = cid.split(".")[0]
        if (code and code in q) or (name and name in q) or (name and _name_fragment_hit(_company_stem(name), q)):
            matched.append(c)
    return matched


def _company_display_name(company: dict) -> str:
    return str(company.get("company_name") or company.get("company_id") or "")


def _render_company(row: dict) -> str:
    """companies 条目 → 一行档案（含指标键原码，供上层相似度/红线解释引用）。"""
    cid = row.get("company_id", "")
    body = "；".join(f"{_FIELD_LABELS[k]} {_fmt(k, row[k])}" for k in _COMPANY_FIELDS if k in row)
    indicators = row.get("indicators") or {}
    if indicators:
        ind = "；".join(f"{k}={_fmt(k, v)}" for k, v in indicators.items())
        body = f"{body}；指标 {ind}" if body else f"指标 {ind}"
    return f"{_company_display_name(row)}（{cid}）公司档案：{body}"


def _render_financials(row: dict, company_name: str) -> str:
    body = "；".join(f"{_FIELD_LABELS[k]} {_fmt(k, row[k])}" for k in _FIN_FIELDS if k in row)
    extra = f"；数据类型 {row['source_type']}" if row.get("source_type") else ""
    return f"{company_name} {row.get('year')} 年财务：{body}{extra}"


def _render_deriv_notes(row: dict, company_name: str) -> str:
    body = "；".join(f"{_FIELD_LABELS[k]} {_fmt(k, row[k])}" for k in _DERIV_FIELDS if k in row)
    extra = f"；数据类型 {row['source_type']}" if row.get("source_type") else ""
    if row.get("zero_disclosed"):
        extra += "；公司明示披露零持仓"
    note = str(row.get("note") or "")
    if note:
        extra += f"；备注 {note}"  # 未披露原因随行给出，支撑上层的缺口声明
    return f"{company_name} {row.get('year')} 年衍生品持仓：{body}{extra}"


def _render_announcement(row: dict, company_name: str) -> str:
    parts = [f"{row.get('year')} 年公告"]
    if row.get("type"):
        parts.append(f"类型 {row['type']}")
    if row.get("title"):
        parts.append(f"《{row['title']}》")
    if row.get("filename"):
        parts.append(f"文件 {row['filename']}")
    if row.get("source_type"):
        parts.append(f"数据类型 {row['source_type']}")
    return f"{company_name} " + "；".join(parts)


def _by_year_desc(rows: list[dict], cid) -> list[dict]:
    """该公司行按年份降序（最新在前；缺 year 的排最后，保持稳定）。"""
    picked = [r for r in rows if r.get("company_id") == cid]
    return sorted(picked, key=lambda r: (r.get("year") is None, -(r.get("year") or 0)))


def _structured_hits(route: str, matched: list[dict], store: dict) -> list[dict]:
    """按路由类别取锁定公司的表行并渲染（裁定 3）；market 无表 → 空列表。

    route → 表：hedge=deriv_notes+financials；profile=companies；
    similarity/general=全部表摘要行（companies→financials→deriv_notes→announcements）。
    多家命中时按公司轮转交错，保证截断后每家公司都有片段（裁定 2）。
    """
    per_company: list[list[dict]] = []
    for c in matched:
        cid = c.get("company_id")
        name = _company_display_name(c)
        rows: list[dict] = []
        if route in ("profile", "similarity", "general"):
            rows.append({"text": _render_company(c), "source_id": f"companies:{cid}", "source_type": "companies"})
        if route in ("hedge", "similarity", "general"):
            # 路由感知排序（2026-12-03 负责人实测两轮校准）：
            # hedge → 套保附注行在前（套保专项是主资料）；general/similarity →
            # 财务行在前（年度序列是营收类问题的主资料）
            # 三分排序（2026-12-03 负责人实测两轮校准）：hedge 套保附注先行；
            # general 财务先行（营收/年度序列是自由问题的主资料）；
            # similarity 维持既有校准序（companies→deriv→fin，Task 10 测试锚定）
            if route == "hedge":
                prim_t, sec_t = "deriv_notes", "financials"
            elif route == "general":
                prim_t, sec_t = "financials", "deriv_notes"
            else:
                prim_t, sec_t = "deriv_notes", "financials"
            prim = _by_year_desc(store.get(prim_t, []), cid)
            sec = _by_year_desc(store.get(sec_t, []), cid)
            renderers = {"financials": _render_financials,
                         "deriv_notes": _render_deriv_notes}
            for r in prim:
                rows.append({"text": renderers[prim_t](r, name),
                             "source_id": f"{prim_t}:{cid}:{r.get('year')}",
                             "source_type": prim_t})
            for r in sec:
                rows.append({"text": renderers[sec_t](r, name),
                             "source_id": f"{sec_t}:{cid}:{r.get('year')}",
                             "source_type": sec_t})
        if route in ("similarity", "general"):
            for r in store.get("announcements", []):
                if r.get("company_id") != cid:
                    continue
                rows.append({
                    "text": _render_announcement(r, name),
                    "source_id": f"announcements:{cid}:{r.get('filename')}",
                    "source_type": "announcements",
                })
        per_company.append(rows)

    merged: list[dict] = []
    for i in range(max((len(r) for r in per_company), default=0)):
        for rows in per_company:
            if i < len(rows):
                merged.append(rows[i])
    return merged


def _embed(text: str) -> list[float]:
    """问题嵌入（bge-m3，1024 维）。薄封装一层，测试经 monkeypatch 替换、不真调服务。

    首次调用常撞上 Ollama 冷加载窗口（模型载入内存需数秒），重试一次
    （2026-12-03 负责人实测 InternalError 的瞬时性修复）。"""
    import time

    from src.lib.ingest import embed_text  # 延迟导入：纯结构化检索不连带加载 pdfplumber

    try:
        return embed_text(text)
    except Exception:
        time.sleep(2)
        return embed_text(text)


def _vector_hits(question: str, collection, k: int, matched: list[dict]) -> list[dict]:
    """向量路（collection = vstore.load() 句柄 {"matrix", "rows"} 或 None）：
    numpy 暴力余弦 top-k；锁定公司按 company_id 过滤，未锁定全库；
    顺序即相似度降序，检索层不做阈值截断（余弦分值与分档阈值不同域）。"""
    from src.lib import vstore

    company_ids = [c.get("company_id") for c in matched] or None
    return vstore.query(collection, _embed(question), k, company_ids)


def _merge_hits(structured: list[dict], vector: list[dict] | None) -> list[dict]:
    """两路合并：按 source_id 去重（结构化优先保留，重复不占配额）。

    双路时按路配额：结构化 ≤5、向量 ≤3，总量 ≤8（2026-12-01 裁定修订）；
    单路（vector=None，即 collection=None）时结构化不受路配额约束，只受
    总量上限 8——路配额是双路场景的语境保全规则，单路没有可保全的语境。
    """
    paths: list[tuple[list[dict], int]] = [
        (structured, len(structured) if vector is None else STRUCTURED_QUOTA)
    ]
    if vector is not None:
        paths.append((vector, VECTOR_QUOTA))
    merged: list[dict] = []
    seen: set[str] = set()
    for hits, quota in paths:
        taken = 0
        for hit in hits:
            if taken >= quota or len(merged) >= MAX_HITS:
                break
            sid = hit["source_id"]
            if sid in seen:
                continue
            seen.add(sid)
            merged.append(hit)
            taken += 1
    return merged


def retrieve(question: str, store: dict, collection=None, k: int = 5) -> list[dict]:
    """规则路由 + 两路检索。hit={text, source_id, source_type}，去重后双路按
    配额（结构化 ≤5 / 向量 ≤3）、总量 ≤8；单路仅受总量上限 8。

    - 未识别公司：结构化路只回一条 gap 提示（brief Step 3「空 + 缺口提示」）。
    - collection=None：仅结构化路。
    """
    route = route_question(question)
    matched = _match_companies(question, store.get("companies", []))
    if route == "market":
        # v1 案例库无行情表：结构化返回空，缺口由上层计算声明（裁定 3）
        structured = []
    elif not matched:
        structured = [{
            "text": "未从问题中识别到公司（未命中 companies.json 公司全名或证券代码前 6 位）：结构化检索跳过，仅执行公告语料检索。",
            "source_id": "gap:no_company",
            "source_type": "gap",
        }]
    else:
        structured = _structured_hits(route, matched, store)

    try:
        vector = (_vector_hits(question, collection, k, matched)
                  if collection is not None else None)
    except Exception as exc:
        # 向量路降级（2026-12-03 负责人实测反馈）：Ollama 未运行/嵌入失败时
        # 只丢向量路，保留结构化结果，并附 gap 说明（上层透传为缺口声明）
        vector = [{"text": f"公告语义检索暂不可用（{exc.__class__.__name__}: {str(exc)[:160]}）——"
                           f"可尝试重启 Ollama 应用后恢复全文检索",
                   "source_id": "gap:vector_degraded", "source_type": "gap"}]
    return _merge_hits(structured, vector)
