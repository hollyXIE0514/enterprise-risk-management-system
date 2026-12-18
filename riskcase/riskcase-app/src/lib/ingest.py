"""公告语料入库：pdfplumber 抽文本 → 固定窗口分块 → Ollama 嵌入 → 本地向量库（vstore）。

三个入口：
- pdf_to_chunks_text(text, filename, ...)  纯函数，测试直接调用
- pdf_to_chunks(path, ...)                 薄包装：_extract_text → 纯函数；空文本判扫描件
- ingest_all(pdf_dir_by_company)           批量嵌入并全量覆写本地向量库（幂等，可重复跑）

块结构 {text, page_start, page_end, chunk_id}，chunk_id = "{company_id}:{filename}#chunk{i}"；
缺口结构 {type: "scanned_pdf", file}——扫描件不入库、不抛异常，对齐 data_gaps 纪律（不走 OCR 硬猜）。
向量召回只用于公告/制度自由文本，向量分数不进任何评分（对齐方案 §4.11）。
"""
import re
from bisect import bisect_right
from pathlib import Path

import pdfplumber

EMBED_MODEL = "bge-m3:latest"  # 负责人 2026-12-01 指定，替代原定 qwen3-embedding（已登记版本变更）
EMBED_DIM = 1024               # bge-m3 dense 输出维度

# 600/70 字符为 512/50 token 的工程近似（中文 ≈1.2 字/token）
CHUNK_CHARS = 600
OVERLAP_CHARS = 70

_PAGE_SEP = "\f"  # _extract_text 的页边界标记（PDF 分页符），分块按它定位页码

_client = None  # ollama.Client 惰性单例


def _extract_text(path: str) -> str:
    """pdfplumber 逐页抽取，页与页之间以 \\f 连接；扫描版 PDF（无文本层）返回空串。"""
    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    return _PAGE_SEP.join(pages)


def _get_client():
    """惰性创建 ollama 客户端（默认 host http://127.0.0.1:11434）。"""
    global _client
    if _client is None:
        import ollama

        _client = ollama.Client()
    return _client


def embed_text(text: str) -> list[float]:
    """单块文本 → bge-m3 嵌入向量；维度不是 1024 视为模型配置错误，直接报错。"""
    embedding = _get_client().embeddings(model=EMBED_MODEL, prompt=text)["embedding"]
    if len(embedding) != EMBED_DIM:
        raise ValueError(f"嵌入维度 {len(embedding)} != 预期 {EMBED_DIM}（模型应为 {EMBED_MODEL}）")
    return embedding


def pdf_to_chunks_text(
    text: str,
    filename: str,
    chunk_chars: int = CHUNK_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
    company_id: str = "",
) -> tuple[list[dict], list[dict]]:
    """固定窗口滑切分块（纯函数，不做任何 IO）。

    相邻块重叠 overlap_chars 字；尾部剩余不足 overlap_chars 时并入上一块，不产生重复尾块。
    page_start/page_end 按 \\f 页标记定位（1 起），无标记文本视为第 1 页。
    """
    if not 0 < overlap_chars < chunk_chars:
        raise ValueError("overlap_chars 必须满足 0 < overlap_chars < chunk_chars")

    page_starts = [0] + [m.end() for m in re.finditer(_PAGE_SEP, text)]

    def page_of(pos: int) -> int:
        return bisect_right(page_starts, pos)  # 1-based 页码

    chunks: list[dict] = []
    step = chunk_chars - overlap_chars
    i = 0
    start = 0
    while start < len(text):
        if chunks and len(text) - start <= overlap_chars:
            break  # 尾部不足一个重叠窗，并入上一块（首块除外：短文本也要有块）
        end = min(start + chunk_chars, len(text))
        piece = text[start:end]
        if piece.strip():
            chunks.append(
                {
                    "text": piece,
                    "page_start": page_of(start),
                    "page_end": page_of(end - 1),
                    "chunk_id": f"{company_id}:{filename}#chunk{i}"
                    if company_id
                    else f"{filename}#chunk{i}",
                }
            )
            i += 1
        start += step
    return chunks, []


def pdf_to_chunks(
    path: str,
    chunk_chars: int = CHUNK_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
    company_id: str = "",
) -> tuple[list[dict], list[dict]]:
    """薄包装：读 PDF 抽文本 → 纯函数分块；抽不出文本判扫描件，进缺口不入库。"""
    text = _extract_text(path)
    filename = Path(path).name
    if not text.strip():
        return [], [{"type": "scanned_pdf", "file": filename}]
    return pdf_to_chunks_text(text, filename, chunk_chars, overlap_chars, company_id)


def ingest_all(pdf_dir_by_company: dict[str, str]) -> dict:
    """批量入库：逐 PDF 抽取分块 → 逐块嵌入 → upsert 进 announcements collection。

    三家公司共用一个公告目录时按文件名前缀认领（如 301358.SZ 只认领 301358_*.pdf），
    避免把别家公告挂到本公司 company_id 下污染检索出处。
    幂等：id 为 sha1(company_id+filename+chunk序号) 稳定派生，重复跑结果一致。
    返回 {"indexed": 入库块数, "gaps": [缺口...]}；扫描件与抽取异常均记缺口，不中断批次。
    """
    from src.lib import vstore  # 延迟导入：纯函数测试无需加载向量库

    vectors: list[list[float]] = []
    rows: list[dict] = []
    indexed = 0
    gaps: list[dict] = []
    for company_id, pdf_dir in pdf_dir_by_company.items():
        code = company_id.split(".")[0]  # "301358.SZ" → 认领前缀 "301358"
        for pdf_path in sorted(Path(pdf_dir).glob(f"{code}*.pdf")):
            filename = pdf_path.name
            try:
                chunks, file_gaps = pdf_to_chunks(str(pdf_path), company_id=company_id)
            except Exception as exc:  # 单文件抽取失败不拖垮整批，记缺口继续
                gaps.append({"type": "extract_error", "file": filename, "company_id": company_id, "error": str(exc)})
                continue
            gaps.extend({**g, "company_id": company_id} for g in file_gaps)
            for c in chunks:
                vectors.append(embed_text(c["text"]))
                rows.append({
                    "text": c["text"],
                    "source_id": f"announcements:{c['chunk_id']}",
                    "company_id": company_id,
                    "filename": filename,
                    "pages": f'{c["page_start"]}-{c["page_end"]}',
                    "chunk_id": c["chunk_id"],
                })
            indexed += len(chunks)
    if vectors:
        vstore.save(vectors, rows)  # 全量覆写（重建语义）；空批次不覆写既有库
    else:
        gaps.append({"type": "nothing_indexed",
                     "note": "没有任何块产出（目录无匹配 PDF 或全部抽取失败），未覆写既有向量库"})
    return {"indexed": indexed, "gaps": gaps}
