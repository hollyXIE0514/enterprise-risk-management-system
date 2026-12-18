"""quality/debate_eval.py：辩论裁决的离线评估（precision / recall）。

标签文件格式（人工标注）：
    {"CLAIM-0001": "FAIL", "CLAIM-0002": "CHALLENGE", "CLAIM-0003": "SUPPORT", ...}
  未列出的主张视为未标注，不参与计算。
"""

from __future__ import annotations

from typing import Iterable


def _prf(predicted: set[str], gold: set[str]) -> dict:
    tp = len(predicted & gold)
    precision = round(tp / len(predicted), 4) if predicted else 0.0
    recall = round(tp / len(gold), 4) if gold else 0.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0
    return {"tp": tp, "precision": precision, "recall": recall, "f1": f1}


def evaluate(labels: dict[str, str], records: Iterable[dict]) -> dict:
    """按 verdict 计算 precision/recall（只算已标注的主张）。"""
    predicted: dict[str, str] = {}
    for record in records:
        claim_id = record.get("claim_id")
        if claim_id in labels:
            predicted[claim_id] = str(record.get("verdict") or "").upper()

    evaluated = len(predicted)
    gold_fail = {cid for cid, verdict in labels.items() if verdict.upper() == "FAIL"}
    gold_challenge = {cid for cid, verdict in labels.items() if verdict.upper() == "CHALLENGE"}

    pred_fail = {cid for cid, verdict in predicted.items() if verdict == "FAIL"}
    pred_challenge = {cid for cid, verdict in predicted.items() if verdict == "CHALLENGE"}

    # 混淆矩阵（在已标注且被辩论覆盖的主张上）
    matrix = {"support": 0, "challenge": 0, "fail": 0}
    for claim_id, verdict in predicted.items():
        key = {"SUPPORT": "support", "CHALLENGE": "challenge", "FAIL": "fail"}.get(verdict)
        if key:
            matrix[key] += 1

    return {
        "labeled": len(labels),
        "evaluated": evaluated,
        "coverage": round(evaluated / len(labels), 4) if labels else 0.0,
        "fail": _prf(pred_fail, gold_fail),
        "challenge": _prf(pred_challenge, gold_challenge),
        "predicted": matrix,
    }
