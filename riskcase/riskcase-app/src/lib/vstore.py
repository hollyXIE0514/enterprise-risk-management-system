"""本地向量库（numpy 暴力余弦）——替代 chromadb（2026-12-03 裁定）。

选型理由：2783×1024 量级下暴力余弦毫秒级返回；无后台压实器、无段锁、
无多进程损坏类故障（chromadb 1.x hnsw 段三度报错后的替换决定）。

存储：vector_store/vectors.npy（行归一化 float32，N×1024）
    + vector_store/rows.json（逐行 {text, source_id, company_id,
      filename, pages, chunk_id}，行序与矩阵对齐）。
save 为全量覆写（重建语义，幂等）；load 缺文件 → None（未重建）。
"""
import json
from pathlib import Path

import numpy as np

APP_ROOT = Path(__file__).resolve().parents[2]
STORE_DIR = APP_ROOT / "vector_store"
VECTORS_FILE = STORE_DIR / "vectors.npy"
ROWS_FILE = STORE_DIR / "rows.json"


def save(vectors: list[list[float]], rows: list[dict]) -> None:
    """全量覆写：行归一化后落盘（查询侧只需点积即余弦）。"""
    assert len(vectors) == len(rows), "向量与行元数据必须一一对应"
    STORE_DIR.mkdir(exist_ok=True)
    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    np.save(VECTORS_FILE, matrix / norms)
    ROWS_FILE.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def load() -> dict | None:
    """返回 {"matrix": ndarray(N,D) 行归一化, "rows": list[dict]}；未重建 → None。"""
    if not (VECTORS_FILE.exists() and ROWS_FILE.exists()):
        return None
    matrix = np.load(VECTORS_FILE)
    rows = json.loads(ROWS_FILE.read_text(encoding="utf-8"))
    return {"matrix": matrix, "rows": rows}


def query(handle: dict, embedding: list[float], k: int = 5,
          company_ids: list[str] | None = None) -> list[dict]:
    """余弦 top-k：embedding 先归一化，与行归一化矩阵点积即余弦相似度；
    company_ids 给定时按行元数据的 company_id 过滤。hit 三键
    {text, source_id, source_type} + similarity（仅排序用，上层不得当阈值）。"""
    matrix, rows = handle["matrix"], handle["rows"]
    q = np.asarray(embedding, dtype=np.float32)
    norm = float(np.linalg.norm(q))
    if norm == 0 or len(rows) == 0:
        return []
    q = q / norm
    sims = matrix @ q
    allowed = set(company_ids) if company_ids else None
    order = np.argsort(-sims)
    out: list[dict] = []
    for i in order:
        row = rows[int(i)]
        if allowed is not None and row.get("company_id") not in allowed:
            continue
        out.append({"text": row["text"],
                    "source_id": row["source_id"],
                    "source_type": "announcements",
                    "similarity": float(sims[int(i)])})
        if len(out) >= k:
            break
    return out
