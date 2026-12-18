"""store/indexes.py：MongoDB 集合名与索引（单点配置，不散落节点代码）。"""

from __future__ import annotations

# 集合名（D 若定同名则在此改，节点代码不感知物理集合名）
COLLECTIONS = {
    "tasks": "dr_tasks",
    "node_runs": "dr_node_runs",
    "reports": "dr_reports",
    "reviews": "dr_reviews",
    "traces": "dr_traces",
    "claims": "dr_claims",
    "provenance": "dr_provenance",
    "verifications": "dr_verifications",
    "audit_packages": "dr_audit_packages",
    "audit_log": "dr_audit_log",
    "users": "dr_users",
    "llm_calls": "dr_llm_calls",
    "feedback": "dr_feedback",
    "quotas": "dr_quotas",
    "worker_metrics": "dr_worker_metrics",
    "edit_snapshots": "dr_edit_snapshots",
    "llm_cache": "dr_llm_cache",
    "upstream_case": "upstream.case_bundles",
    "upstream_derivative": "upstream.derivative_bundles",
}

# 索引：(collection_key, [(field, direction), ...], unique)
INDEXES = [
    ("tasks", [("task_id", 1)], True),
    ("node_runs", [("task_id", 1), ("node", 1), ("input_fingerprint", 1)], True),
    ("reports", [("report_id", 1)], True),
    ("reports", [("task_id", 1), ("report_version", 1)], True),
    # 幂等：同任务同内容只发布一次
    ("reports", [("task_id", 1), ("content_signature", 1)], False),
    # 审核历史：每任务每轮一条（round 唯一），不覆盖
    ("reviews", [("task_id", 1), ("round", 1)], True),
    ("traces", [("task_id", 1), ("started_at", 1)], False),
    # 核查空间：每任务每版本每阶段一条，覆盖保存
    ("verifications", [("task_id", 1), ("report_version", 1), ("stage", 1)], True),
    # 交接包：每任务每版本一份
    ("audit_packages", [("task_id", 1), ("report_version", 1)], True),
    # 审计日志：按任务与时间检索
    ("audit_log", [("task_id", 1), ("at", 1)], False),
    ("users", [("username", 1)], True),
    ("llm_calls", [("task_id", 1), ("at", 1)], False),
    ("feedback", [("task_id", 1), ("at", 1)], False),
    ("quotas", [("tenant", 1)], True),
    ("worker_metrics", [("at", 1)], False),
    ("edit_snapshots", [("task_id", 1), ("at", 1)], False),
    ("llm_cache", [("prompt_hash", 1)], True),
    ("upstream_case", [("bundle_id", 1)], True),
    ("upstream_derivative", [("bundle_id", 1)], True),
]


def ensure_indexes(db) -> None:
    """幂等建索引（启动时调用）。"""
    for coll_key, fields, unique in INDEXES:
        name = COLLECTIONS[coll_key]
        db[name].create_index(fields, unique=unique)
